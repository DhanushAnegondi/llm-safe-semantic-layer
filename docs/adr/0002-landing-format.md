# ADR-0002 Landing format and partitioning of raw events

Status: proposed (M0.3, 2026-12-12). Door: one-way (raw is the replay source; every rebuild reads it).

## Context
Raw events never enter a database (settled). The collector must ack only after the event is durable (RMQ-11:
unacked deliveries requeue), late events arrive days after their event time (refunds), and the hourly job needs a clean
"this hour is complete" signal. Volume: ~8k events/day at 1x, ~650 B each (inferred).

## Options

| | A. JSONL by collector arrival hour, ack after fsync | B. Parquet file per ack batch, partitioned by event hour |
|---|---|---|
| Durability before ack | append + fsync per batch (<= 200 msgs or 1 s) | write and close a Parquet file per batch, or buffer the hour in memory and ack late (prefetch-bound) |
| Files per day 1x | 24 hours x 1-3 segments = ~50 (inferred) | 1 s batches at peak: up to ~8k tiny files/day (inferred) |
| Files per day 10x | ~50 (bigger segments) | ~30k+ tiny files/day (inferred) |
| Bytes 1x / 10x per day | 5.2 MB / 52 MB plain text (inferred) | ~1.5 MB / 15 MB compressed (inferred) |
| Late event (refund +6 days) | lands in today's partition; no old partition touched | rewrites or adds files to a 6-day-old partition; the hourly job must reread old partitions |
| Client clock bug (1970) | no effect on layout | creates 1970 partitions (de-design 8) |
| Torn write on crash | truncate to last newline on restart; line was not acked | partial Parquet file unreadable; needs temp + rename per batch |
| Completeness signal | `_CLOSED` manifest when the collector clock passes H+1 | none natural: event-time hours never close |
| Typed | no: untyped raw, typed in Spark with failed-parse counts | typed at the edge: a schema break fails the collector |

## Decision
A. Raw stays untyped and partitioned by arrival (de-design-principles 8). Exactly-once effect comes from dedup on the
producer's deterministic `event_id` plus the semilattice merge (streaming 1-2), so duplicate lines from redelivery are
harmless. Compression is skipped: append + fsync on a gzip stream leaves a torn member on crash, and 160 MB per 30 days
is small.

## Reverse triggers
- Landing exceeds 20 GB or a full rebuild read takes over 10 min: add a nightly compaction of closed hours to Parquet
  (closed hours never change, so compaction is a pure copy plus manifest swap).
- A second collector: per-collector `_CLOSED` markers and a close rule over registered collectors.
