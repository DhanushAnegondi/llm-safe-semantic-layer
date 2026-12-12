# Airflow source cards (M0.2a)
Fetched 2026-12-12. Airflow doc version shown: 3.4.1 (core docs). Task SDK API page shows its own version "1.4.1".

## AF-1 dag decorator and imports
claim: DAGs authored with @dag from airflow.sdk. The page shows the import "from airflow.sdk import BaseOperator, dag, task"; the exact line "from airflow.sdk import dag, task" was not found verbatim.
url: https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/dags.html#the-dag-decorator
version: 3.4.1
fetched: 2026-12-12
quote: "Or, you can use the `@dag` decorator to turn a function into a Dag generator"

## AF-2 schedule
claim: schedule is the DAG argument for run timing; default changed to None in 3.0.
url: https://airflow.apache.org/docs/task-sdk/stable/api.html#airflow.sdk.DAG
version: task-sdk 1.4.1
fetched: 2026-12-12
quote: "If provided, this defines the rules according to which DAG runs are scheduled."

## AF-3 catchup
claim: catchup defaults to False in the SDK; True lets the scheduler create runs for missed intervals.
url: https://airflow.apache.org/docs/task-sdk/stable/api.html#airflow.sdk.DAG
version: task-sdk 1.4.1
fetched: 2026-12-12
quote: "Perform scheduler catchup (or only run latest)? Defaults to False"
also url: https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/dag-run.html#catchup (3.4.1) quote: "the scheduler will kick off a Dag Run for any scheduled run time that has not been run since the last run"

## AF-4 max_active_runs
claim: DAG-level cap on concurrent runs. Only a short description was returned; default not captured: unverified. The scheduler page does not mention it.
url: https://airflow.apache.org/docs/task-sdk/stable/api.html#airflow.sdk.DAG
version: task-sdk 1.4.1
fetched: 2026-12-12
quote: "maximum number of active DAG runs"

## AF-5 retries
claim: retries is an operator (BaseOperator) argument, set per task or via default_args.
url: https://airflow.apache.org/docs/task-sdk/stable/api.html#airflow.sdk.BaseOperator
version: task-sdk 1.4.1
fetched: 2026-12-12
quote: "the number of retries that should be performed before failing the task"

## AF-6 data interval
claim: Each run has a data interval; a run is usually scheduled after its interval ended (so the hourly run for 10:00-11:00 starts at 11:00).
url: https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/dag-run.html#data-interval
version: 3.4.1
fetched: 2026-12-12
quote: "Each Dag run in Airflow has an assigned "data interval" that represents the time range it operates in."
also quote: "a Dag run is usually scheduled after its associated data interval has ended."
note: page example is daily; hourly is our inference.

## AF-7 template variables
claim: logical_date, data_interval_start, data_interval_end exist as template variables.
url: https://airflow.apache.org/docs/apache-airflow/stable/templates-ref.html#variables
version: 3.4.1
fetched: 2026-12-12
quote: "A date-time that logically identifies the current Dag run."  (logical_date)
also quotes: "Start of the data interval. Added in version 2.2." / "End of the data interval. Added in version 2.2."

## AF-8 rerun or backfill one interval from CLI
claim: airflow backfill create --dag-id --from-date --to-date (both inclusive) with --reprocess-behavior none|failed|completed re-runs a window; airflow tasks clear re-runs task instances; airflow dags trigger --logical-date creates one run.
url: https://airflow.apache.org/docs/apache-airflow/stable/cli-and-env-variables-ref.html#airflow-backfill-create
version: 3.4.1
fetched: 2026-12-12
quote: "‘none’ (Missing Runs), ‘failed’ (Missing and Errored Runs), or ‘completed’ (All Runs)."
also quotes: "Backfill window start (inclusive)." / "Clear a set of task instance, as if they never ran" (anchor #airflow-tasks-clear)
note: whether from==to gives exactly one hourly run is not stated: unverified.

## AF-9 docker compose services
claim: Official compose has airflow-api-server, airflow-scheduler, airflow-dag-processor, airflow-triggerer, postgres, redis; it uses CeleryExecutor, NOT LocalExecutor, and is for learning, not production. A LocalExecutor variant is not documented on that page: unsupported (our change would be ours, unverified).
url: https://airflow.apache.org/docs/apache-airflow/stable/howto/docker-compose/index.html
version: 3.4.1
fetched: 2026-12-12
quote: "All these services allow you to run Airflow with CeleryExecutor."
also quote: "airflow-dag-processor - The Dag processor parses Dag files."
fetch command (page): curl -LfO 'https://airflow.apache.org/docs/apache-airflow/3.4.1/docker-compose.yaml'

## AF-10 LocalExecutor
claim: LocalExecutor spawns task processes as sub-processes of the scheduler on the same node; parallelism caps them.
url: https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/executor/local.html
version: 3.4.1
fetched: 2026-12-12
quote: "LocalExecutor runs tasks by spawning processes in a controlled fashion on the scheduler node."

AF-L (lead, 2026-12-12). The official 3.4 compose is CeleryExecutor only (fact-check M0.2). LocalExecutor with
api-server, scheduler and dag-processor is proven on this machine: replay-engine runs `apache/airflow:3.4.1-python3.12`
with `AIRFLOW__CORE__EXECUTOR: LocalExecutor`, all three containers healthy for 19 h (`docker ps`, 18:00 UTC).
