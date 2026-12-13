import argparse
import json
import os
import sys
from dataclasses import asdict
from datetime import UTC, date, datetime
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
    verify_cmd = sub.add_parser("verify", help="verify an Ossie export's drafts, or the certified catalog, on data")
    verify_cmd.add_argument("export", nargs="?", type=Path)
    verify_cmd.add_argument("--out", type=Path, help="drafts directory (default: SEMANTIC_DRAFTS_DIR/<today>)")
    verify_cmd.add_argument("--certified", action="store_true")
    certify_cmd = sub.add_parser("certify", help="write one verified draft object into the certified catalog")
    certify_cmd.add_argument("object_ref", metavar="kind:name")
    certify_cmd.add_argument("--owner", required=True)
    certify_cmd.add_argument("--drafts", type=Path, required=True, help="directory holding verify_report.json")
    certify_cmd.add_argument("--reviewed-by")
    certify_cmd.add_argument("--origin-reason")
    onto = sub.add_parser("ontology", help="Auto Ontology: mint a token, refresh drafts, convert an export")
    onto_sub = onto.add_subparsers(dest="ontology_command", required=True)
    onto_sub.add_parser("token")
    refresh_cmd = onto_sub.add_parser("refresh")
    refresh_cmd.add_argument("--out", type=Path)
    refresh_cmd.add_argument("--day", type=date.fromisoformat, default=datetime.now(UTC).date())
    convert_cmd = onto_sub.add_parser("convert")
    convert_cmd.add_argument("export", type=Path)
    convert_cmd.add_argument("--out", type=Path, required=True)
    return parser


def print_report(result) -> None:
    from semlayer.ontology.client import plain

    print(json.dumps(plain(asdict(result))))


def ontology(args, semantic: Path) -> None:
    from semlayer.ontology import client as ao

    url = os.environ.get("AO_API_URL", "http://localhost:3000")
    token_file = Path(os.environ.get("AO_TOKEN_FILE", "data/secrets/ao_token"))
    if args.ontology_command == "token":
        ao.mint_token(url, os.environ["AUTO_ONTOLOGY_ADMIN_EMAIL"], os.environ["AUTO_ONTOLOGY_ADMIN_PASSWORD"],
                      token_file)
        print(f"token written to {token_file} (0600)")
    elif args.ontology_command == "convert":
        models, metrics, rejected = ao.write_drafts(args.export.read_text(), args.out)
        print(json.dumps({"models": [m.name for m in models], "metrics": [m.name for m in metrics],
                          "rejected": [v.name for v in rejected]}))
    else:
        import psycopg

        client = ao.AOClient(url, token_file.read_text().strip())
        client.ensure_connection("postgres", ao.WAREHOUSE, "ontology_reader", os.environ["WH_ONTOLOGY_PASSWORD"],
                                 ["core"])
        out = args.out or Path(os.environ["SEMANTIC_DRAFTS_DIR"])
        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            print_report(ao.refresh(client, conn, out, args.day, semantic / "golden" / "reference"))


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    semantic = Path(os.environ.get("SEMANTIC_DIR", "semantic"))
    if args.command == "ontology":
        return ontology(args, semantic)
    if args.command == "certify":
        from semlayer.ontology.certify import CertifyRefused, certify
        from semlayer.ontology.verify import Verdict, VerifyReport

        doc = json.loads((args.drafts / "verify_report.json").read_text())
        report = VerifyReport(tuple(Verdict(**v) for v in doc["verdicts"]), doc["summary"], doc["drafts_sha256"])
        try:
            print(certify(args.object_ref, report, args.drafts, semantic, args.owner, semantic / "golden" / "reference",
                          args.reviewed_by, args.origin_reason))
        except CertifyRefused as e:
            print(f"refused: {e}", file=sys.stderr)
            raise SystemExit(1) from None
        return
    if args.command == "verify":
        if args.certified == bool(args.export):
            parser.error("verify needs an export file or --certified, not both")
        import psycopg

        from semlayer.ontology import client as ao
        from semlayer.ontology import verify as ver

        with psycopg.connect(os.environ["WH_LOADER_DSN"]) as conn:
            if args.certified:
                from semlayer.catalog import load_catalog

                result = ver.verify_certified(conn, load_catalog(semantic), semantic / "golden" / "reference")
                print_report(result)
                if result.summary.get("rejected"):
                    raise SystemExit(1)
                return
            else:
                out = args.out or Path(os.environ["SEMANTIC_DRAFTS_DIR"]) / datetime.now(UTC).date().isoformat()
                print_report(ao.verify_export(args.export.read_text(), conn, out, semantic / "golden" / "reference"))
        return
    from semlayer.catalog import load_catalog

    catalog = load_catalog(semantic)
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
