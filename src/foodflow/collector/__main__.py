import argparse
import logging
import os
import sys
from pathlib import Path

from foodflow.collector.consumer import dlq_replay, run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m foodflow.collector")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run")
    replay = sub.add_parser("dlq-replay")
    replay.add_argument("--limit", type=int, required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    url = os.environ["RABBITMQ_URL"]
    if args.command == "run":
        run(url, Path(os.environ["LANDING_DIR"]))
    else:
        print(dlq_replay(url, args.limit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
