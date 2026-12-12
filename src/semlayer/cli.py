import argparse
import json
import os
from dataclasses import asdict
from pathlib import Path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="semlayer")
    sub = parser.add_subparsers(dest="command", required=True)
    compile_cmd = sub.add_parser("compile", help="compile a JSON query spec to SQL")
    compile_cmd.add_argument("spec")
    compile_cmd.add_argument("--dialect", choices=["postgres", "bigquery"], default="postgres")
    sub.add_parser("check", help="load the certified catalog and build the join graph")
    ask_cmd = sub.add_parser("ask", help="answer a question through the LLM selector and the runner")
    ask_cmd.add_argument("question")
    ask_cmd.add_argument("--role", required=True, help="caller role, asserted by this entry point, not authenticated")
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    from semlayer.catalog import load_catalog

    catalog = load_catalog(Path(os.environ.get("SEMANTIC_DIR", "semantic")))
    if args.command == "ask":
        import anthropic

        from semlayer.runner import ask

        client = anthropic.Anthropic(timeout=30, max_retries=0)
        result = ask(args.question, args.role, catalog, client, os.environ["SELECTOR_MODEL"],
                     os.environ["WH_RUNNER_DSN"])
        print(json.dumps(asdict(result), default=str))
        if getattr(result, "action", None) in ("rejected", "ask_back"):
            raise SystemExit(1 if result.action == "rejected" else 3)
        return
    from semlayer.graph import build_graph

    graph = build_graph(catalog)
    if args.command == "check":
        print(f"{catalog.definitions_version} models={len(catalog.models)} metrics={len(catalog.metrics)}")
        return
    from semlayer.compiler import compile
    from semlayer.spec import from_json
    from semlayer.validate import validate

    print(compile(validate(from_json(json.loads(args.spec)), catalog, graph, None), catalog, args.dialect).sql)


if __name__ == "__main__":
    main()
