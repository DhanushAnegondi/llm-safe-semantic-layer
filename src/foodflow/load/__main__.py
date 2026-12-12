import argparse
import os
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from pyspark.sql import SparkSession

from foodflow.load.merge import rebuild, run_hour


def main() -> None:
    parser = argparse.ArgumentParser(prog="foodflow.load")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("rebuild").add_argument("--schema", default="core_rebuild")
    commands.add_parser("merge-hour").add_argument("hour", help="arrival hour, e.g. 2026-12-12T18")
    args = parser.parse_args()
    landing, staging = Path(os.environ["LANDING_DIR"]), Path(os.environ["STAGING_DIR"])
    spark = SparkSession.builder.remote(os.environ["SPARK_REMOTE"]).getOrCreate()
    with psycopg.connect(os.environ["WH_LOADER_DSN"], autocommit=True) as conn:
        if args.command == "rebuild":
            print(rebuild(conn, spark, landing, staging, args.schema))
        else:
            hour = datetime.strptime(args.hour, "%Y-%m-%dT%H").replace(tzinfo=UTC)
            print(run_hour(conn, spark, landing, staging, hour, lambda c: None))


if __name__ == "__main__":
    main()
