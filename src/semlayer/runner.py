import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime

import anthropic
import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from semlayer.compiler import compile
from semlayer.graph import build_graph
from semlayer.model import Catalog, Compiled, Spec, SpecError
from semlayer.selector.select import Selection, select
from semlayer.selector.values import load_value_index

KNOWN_ROLE = "select %(role)s = 'admin' or exists (select 1 from ops.analyst_region where role_name = %(role)s)"
DATA_AS_OF = "select max(interval_end) from ops.batch_log where pipeline = 'orders_hourly' and status = 'success'"
AUDIT = """
insert into ops.query_audit (session_user_name, caller_role, question, spec, sql_text, sql_sha256, metric_versions,
                             definitions_version, row_count, status, error, duration_ms, data_as_of)
values (session_user, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


@dataclass(frozen=True)
class Answer:
    columns: list[str]
    rows: list[tuple]
    metric_versions: dict[str, int]
    definitions_version: str
    sql_sha256: str
    caller_role: str
    data_as_of: datetime | None


class AuditFailed(RuntimeError):
    pass


def write_audit(conn: psycopg.Connection, caller_role: str, status: str, question: str | None = None,
                spec: Spec | None = None, compiled: Compiled | None = None, row_count: int | None = None,
                error: str | None = None, duration_ms: int | None = None, data_as_of: datetime | None = None) -> None:
    """Fail-closed: the runner holds INSERT but not SELECT on ops.query_audit, so no `returning` (M1.2 review)."""
    spec_json = Jsonb(asdict(spec), dumps=lambda obj: json.dumps(obj, default=str)) if spec else None
    try:
        with conn.transaction():
            conn.execute(AUDIT, (
                caller_role, question, spec_json, compiled and compiled.sql, compiled and compiled.sql_sha256,
                Jsonb(compiled.metric_versions) if compiled else None, compiled and compiled.definitions_version,
                row_count, status, error, duration_ms, data_as_of))
    except psycopg.Error as exc:
        raise AuditFailed(f"audit insert failed, answer withheld: {exc}") from exc


def run_spec(spec: Spec, caller_role: str, catalog: Catalog, dsn: str, timeout_ms: int = 10_000,
             question: str | None = None) -> Answer:
    started = time.monotonic()
    compiled = data_as_of = failure = None
    columns: list[str] = []
    rows: list[tuple] = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        try:
            with conn.transaction():
                conn.execute("set transaction read only")
                if not conn.execute(KNOWN_ROLE, {"role": caller_role}).fetchone()[0]:
                    raise PermissionError(f"unknown caller role {caller_role!r}")
                data_as_of = conn.execute(DATA_AS_OF).fetchone()[0]
                compiled = compile(spec, catalog)
                conn.execute(sql.SQL("set local role {}").format(sql.Identifier(caller_role)))
                conn.execute("select set_config('statement_timeout', %s, true)", (f"{timeout_ms}ms",))
                cur = conn.execute(compiled.sql, prepare=True)  # a prepared statement refuses stacked commands
                columns = [c.name for c in cur.description]
                rows = cur.fetchall()
            status = "ok"
        except (PermissionError, SpecError) as exc:
            failure, status = exc, "rejected"
        except psycopg.errors.QueryCanceled as exc:
            failure, status = exc, "timeout"
        except Exception as exc:  # every failure is audited, then re-raised
            failure, status = exc, "error"
        write_audit(conn, caller_role, status, question, spec, compiled, None if failure else len(rows),
                    str(failure) if failure else None, round((time.monotonic() - started) * 1000), data_as_of)
    if failure:
        raise failure
    return Answer(columns, rows, compiled.metric_versions, compiled.definitions_version, compiled.sql_sha256,
                  caller_role, data_as_of)


def ask(question: str, caller_role: str, catalog: Catalog, client: anthropic.Anthropic, model: str,
        dsn: str) -> Answer | Selection:
    """caller_role is asserted by the trusted entry point (CLI --role in the demo), not authenticated."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        if not conn.execute(KNOWN_ROLE, {"role": caller_role}).fetchone()[0]:
            write_audit(conn, caller_role, "rejected", question, error="unknown caller role")
            raise PermissionError(f"unknown caller role {caller_role!r}")
        values = load_value_index(conn)
        try:
            selection = select(question, catalog, build_graph(catalog), client, model, values)
        except Exception as exc:  # an LLM failure is audited too, then re-raised
            write_audit(conn, caller_role, "error", question, error=repr(exc))
            raise
        if selection.action != "query":
            write_audit(conn, caller_role, selection.action, question, error=selection.message)
            return selection
    return run_spec(selection.spec, caller_role, catalog, dsn, question=question)
