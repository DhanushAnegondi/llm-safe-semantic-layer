import argparse
import json
import os
import sys
import time
from dataclasses import asdict, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import psycopg
import yaml

from semlayer.model import MetricDef, ModelDef
from semlayer.ontology.certify import digest
from semlayer.ontology.convert import ossie_to_drafts
from semlayer.ontology.verify import Verdict, VerifyReport, report, verify

WAREHOUSE = "warehouse"


def utc(value: str) -> datetime:
    t = datetime.fromisoformat(value)
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def is_ready(status: dict, t0: datetime) -> bool:
    success, failure = (status.get(k) and utc(status[k]) for k in ("last_success_at", "last_failure_at"))
    return (not status["running"] and status["calculated"] and bool(success) and success > t0
            and (not failure or failure <= success))


class AOClient:
    def __init__(self, base_url: str, token: str, transport: httpx.BaseTransport | None = None) -> None:
        self.http = httpx.Client(base_url=base_url, headers={"x-api-key": token}, timeout=30, transport=transport)
        self.t0: datetime | None = None

    def ensure_connection(self, host: str, database: str, user: str, password: str, schemas: list[str]) -> str:
        body = {"connection": {"type": "postgresql", "host": host, "database": database, "user": user,
                               "password": password, "schemas": schemas}}
        tested = self.http.post("/api/connections/test", json=body)
        tested.raise_for_status()
        if not tested.json().get("success"):
            raise RuntimeError(f"connection test failed for {database}")
        created = self.http.post("/api/connections", json=body)
        if created.status_code == 422 and "already exists" in created.text:
            return database
        created.raise_for_status()
        return created.json()["data"]["database_name"]

    def enable_compilation(self) -> None:
        self.t0 = datetime.now(UTC)
        self.http.put("/api/configurations/semantic-compilation", json={"enabled": True}).raise_for_status()

    def status(self) -> dict:
        response = self.http.get("/api/semantic-compilation/status")
        response.raise_for_status()
        return response.json()

    def wait_ready(self, deadline_s: int = 1800, every_s: int = 15) -> dict:
        t0, end = self.t0 or datetime.now(UTC), time.monotonic() + deadline_s
        while not is_ready(status := self.status(), t0):
            if time.monotonic() > end:
                raise TimeoutError(f"semantic compilation not ready after {deadline_s}s: {status}")
            time.sleep(every_s)
        return status

    def databases(self) -> list[dict]:
        response = self.http.get("/api/datasources/dbs")
        response.raise_for_status()
        return response.json()["data"]

    def database_id(self, name: str) -> str:
        found = [d["id"] for d in self.databases() if d.get("name") == name]
        if not found:
            raise LookupError(f"database {name!r} is not in the Auto Ontology catalog")
        return found[0]

    def export_ossie(self, database_ids: list[str]) -> str:
        response = self.http.post("/api/model/export", json={"databases": database_ids, "format": "ossie",
                                                             "include_ontology": False})
        response.raise_for_status()
        return response.text


def mint_token(base_url: str, email: str, password: str, token_file: Path,
               transport: httpx.BaseTransport | None = None) -> None:
    with httpx.Client(base_url=base_url, headers={"origin": base_url}, timeout=30, transport=transport) as http:
        http.post("/api/auth/sign-in/email", json={"email": email, "password": password}).raise_for_status()
        minted = http.post("/api/api-tokens", json={"name": "semlayer"})
        minted.raise_for_status()
        token = minted.json()["token"]
    token_file.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token)


def plain(obj: object) -> object:
    if isinstance(obj, dict):
        return {k: plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [plain(v) for v in obj]
    return str(obj) if isinstance(obj, (Decimal, date)) else obj


def write_drafts(export: str, target: Path) -> tuple[list[ModelDef], list[MetricDef], list[Verdict]]:
    models, metrics, unconvertible = ossie_to_drafts(export)
    target.mkdir(parents=True, exist_ok=True)
    (target / "export.ossie.yaml").write_text(export)
    for m in models:
        (target / f"{m.name}.yaml").write_text(yaml.safe_dump(plain(asdict(m)), sort_keys=False))
    (target / "metrics.yaml").write_text(yaml.safe_dump({"metrics": plain([asdict(m) for m in metrics])},
                                                        sort_keys=False))
    return models, metrics, unconvertible


def verify_export(export: str, conn: psycopg.Connection, target: Path, reference_sql_dir: Path) -> VerifyReport:
    models, metrics, unconvertible = write_drafts(export, target)
    result = report([*unconvertible, *verify(models, metrics, conn, None, reference_sql_dir).verdicts], None)
    result = replace(result, drafts_sha256={p.name: digest(p) for p in sorted(target.glob("*.yaml"))
                                            if p.name != "export.ossie.yaml"})
    (target / "verify_report.json").write_text(json.dumps(plain(asdict(result)), indent=1))
    return result


def refresh(client: AOClient, conn: psycopg.Connection, out_dir: Path, day: date,
            reference_sql_dir: Path) -> VerifyReport:
    client.enable_compilation()
    client.wait_ready()
    export = client.export_ossie([client.database_id(WAREHOUSE)])
    return verify_export(export, conn, out_dir / day.isoformat(), reference_sql_dir)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="semlayer.ontology.client")
    parser.add_argument("command", choices=["token", "status", "dbs"])
    parser.add_argument("--url", default=os.environ.get("AO_API_URL", "http://localhost:3000"))
    parser.add_argument("--token-file", type=Path,
                        default=Path(os.environ.get("AO_TOKEN_FILE", "data/secrets/ao_token")))
    args = parser.parse_args(argv)
    try:
        if args.command == "token":
            mint_token(args.url, os.environ["AUTO_ONTOLOGY_ADMIN_EMAIL"], os.environ["AUTO_ONTOLOGY_ADMIN_PASSWORD"],
                       args.token_file)
            print(f"token written to {args.token_file} (0600)")
            return 0
        client = AOClient(args.url, args.token_file.read_text().strip())
        if args.command == "status":
            print(json.dumps(client.status()))
        else:
            for d in client.databases():
                print(d["id"], d.get("name"))
    except httpx.HTTPStatusError as e:
        print(f"{e.request.method} {e.request.url.path} -> {e.response.status_code}: {e.response.text[:300]}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
