# Warehouse consumer contract

What a reader of `core` can rely on (design.md section 5, ruling R3).

| Item | Promise |
|---|---|
| Restatement window | `fct_orders` rows change up to 7 days after `placed_at` (late lifecycle events). Refunds never move an order's day: they are dated by `refunded_date_local`. |
| Closed periods | none filed externally; restate in place. Golden values run on a frozen fixture. |
| As-reported vs as-of | as-of = current tables; as-reported = the fixture snapshot `tests/fixtures/warehouse.sql` plus `ops.batch_log`. |
| Deletes | none in the source; orders never deleted, dims soft-deleted (`is_active`). |

Row access: the three order facts carry `region` and are filtered by row-level security. An analyst role sees its own
region, `admin` and `ontology_reader` see all rows, dims are unrestricted.
