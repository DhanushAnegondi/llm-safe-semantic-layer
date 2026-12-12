# ADR-0001 Spark execution and the fact write path

Status: proposed (M0.3, 2026-12-12). Door: one-way (image layout, compose topology, where JVM memory lives).

## Context
`orders_hourly` folds one closed arrival hour of events (hundreds of orders, ~1,000 events; ~250k events once for the
history hour) and merges into Postgres facts. Spark is settled by the user; how it runs is not. Laptop: ~8 GB available
(`free -g`, measured), container total must stay under ~6 GB.

## Options

| | A. Spark Connect server container + `pyspark-client` in Airflow | B. `pyspark` local mode inside the Airflow image |
|---|---|---|
| Containers | +1 (`spark-connect`) | +0 |
| Version coupling | client pinned to server 4.3.0 (SPK-4) | one package |
| Resident memory 1x | ~0.5 GB idle JVM, limit 1.25 GB (inferred) | 0 idle |
| Peak memory 1x / 10x | inside Spark limit; 10x = 10k events/h, same limit (inferred) | +0.8-1 GB inside the scheduler cgroup per run (inferred) |
| Failure isolation | Spark OOM kills the Spark container; scheduler lives | LocalExecutor runs tasks as scheduler sub-processes (AF-10): an OOM can take the scheduler |
| Airflow image size | +~5 MB client (inferred) | +~350 MB pyspark + ~300 MB JDK (inferred) |
| Files read | server side: landing volume mounted in Spark (SPK-6, inference) | local |
| Writes | none from Spark: folded rows return as Arrow to the task (SPK-6); task writes Postgres | same |
| Definition of done | PLAN item 1 names a Spark 4 Connect server | violates PLAN item 1 |

Write path inside both: Spark JDBC into a staging table was rejected. Postgres does not support JDBC `truncate`
overwrite (fact-check correction to SPK-9), so overwrite drops and recreates, and a JDBC write plus a separate merge is
two commits. The task collects the folded rows and runs COPY + merge + DQ gate + batch log in one Postgres transaction:
unit of commit = unit of retry = one arrival hour (de-design-principles 1). No JDBC driver is needed on the server.

## Decision
A. Costs ~0.5 GB resident and one container; buys scheduler isolation, a slim Airflow image and the PLAN topology.

## Consequences
- `LANDING_DIR` is mounted at the same path in collector, Spark and Airflow.
- Collect-to-client caps the hour size: fine at 1x and 10x (tens of thousands of rows, a few MB).

## Reverse triggers
- Available host memory under 1 GB during `orders_hourly`: move to B on a dedicated task container.
- Two consecutive Connect session failures not explained by the job.
- Folded rows per hour above 200k: write Parquet to a shared volume and COPY from the task instead of collecting.
