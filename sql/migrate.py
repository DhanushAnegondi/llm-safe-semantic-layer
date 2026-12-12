import os
import sys
import time
from pathlib import Path

import psycopg
from psycopg import errors

MIGRATIONS = Path(__file__).parent / "migrations"
PASSWORD_ENV = {
    "wh.loader_pw": "WH_LOADER_PASSWORD",
    "wh.runner_pw": "WH_RUNNER_PASSWORD",
    "wh.ontology_pw": "WH_ONTOLOGY_PASSWORD",
    "wh.sim_pw": "WH_SIM_PASSWORD",
}
LOCK_TIMEOUT = "5s"
ATTEMPTS = 3


def apply(dsn: str, passwords: dict[str, str]) -> list[str]:
    applied = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(
            "create table if not exists public.schema_migrations "
            "(version text primary key, applied_at timestamptz not null default now())"
        )
        for setting, value in passwords.items():
            conn.execute("select set_config(%s, %s, false)", (setting, value))
        for path in sorted(MIGRATIONS.glob("*.sql")):
            for attempt in range(ATTEMPTS):
                try:
                    if apply_one(conn, path):
                        applied.append(path.name)
                    break
                except errors.LockNotAvailable:
                    if attempt == ATTEMPTS - 1:
                        raise
                    time.sleep(0.5 * 2**attempt)
    return applied


def apply_one(conn: psycopg.Connection, path: Path) -> bool:
    with conn.transaction():
        conn.execute("select pg_advisory_xact_lock(hashtext('wh_migrate'))")
        conn.execute(f"set local lock_timeout = '{LOCK_TIMEOUT}'")
        done = conn.execute(
            "select 1 from public.schema_migrations where version = %s", (path.name,)
        ).fetchone()
        if done:
            return False
        conn.execute(path.read_text())
        conn.execute("reset role")
        conn.execute("insert into public.schema_migrations (version) values (%s)", (path.name,))
        return True


def main() -> None:
    passwords = {setting: os.environ[name] for setting, name in PASSWORD_ENV.items()}
    for name in apply(os.environ["MIGRATE_DSN"], passwords):
        print("applied", name)


if __name__ == "__main__":
    sys.exit(main())
