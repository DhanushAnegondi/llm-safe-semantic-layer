import json
import logging
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from obskit import CheckResult, emit, freshness, missing, volume

T0 = datetime(2026, 7, 1, 0, 0, tzinfo=UTC)


class Cursor:
    def __init__(self, rows, rowcount=-1):
        self.rows = rows
        self.rowcount = rowcount

    def fetchone(self):
        return self.rows[0]

    def fetchall(self):
        return self.rows


class CannedConn:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, query, params=None):
        return Cursor(self.rows)


class AlertConn:
    def __init__(self):
        self.keys = set()
        self.inserted = []

    def execute(self, query, params):
        key = params[0]
        if key in self.keys:
            return Cursor([], rowcount=0)
        self.keys.add(key)
        self.inserted.append(params)
        return Cursor([], rowcount=1)


def failing(name="freshness"):
    return CheckResult(name, "fail", 3.0, 2.0, {"table": "core.fct_orders"})


def test_missing_share_per_column_is_nulls_over_rows():
    conn = CannedConn([(4, 1, 0)])
    result = missing(conn, "core.fct_orders", ["a", "b"], max_null_share=0.2)
    assert result.status == "fail"
    assert result.observed == 0.25
    assert result.threshold == 0.2
    assert result.details["shares"] == {"a": 0.25, "b": 0.0}


def test_missing_share_equal_to_limit_is_ok():
    result = missing(CannedConn([(4, 1)]), "core.fct_orders", ["a"], max_null_share=0.25)
    assert result.status == "ok"


def test_missing_on_no_rows_is_ok_with_zero_share():
    result = missing(CannedConn([(0, 0)]), "core.fct_orders", ["a"], max_null_share=0.1)
    assert (result.status, result.observed) == ("ok", 0.0)


def test_freshness_lag_is_measured_against_injected_as_of():
    conn = CannedConn([(T0 + timedelta(hours=10),)])
    limit = timedelta(hours=2)
    args = (conn, "core.fct_weather_hourly", "hour_utc", limit)
    ok = freshness(*args, T0 + timedelta(hours=11, minutes=30))
    late = freshness(*args, T0 + timedelta(hours=12, minutes=30))
    assert (ok.status, ok.observed, ok.threshold) == ("ok", 1.5, 2.0)
    assert (late.status, late.observed) == ("fail", 2.5)


def test_freshness_of_empty_table_fails_without_observed():
    result = freshness(CannedConn([(None,)]), "core.fct_orders", "arrival_hour", timedelta(hours=2), T0)
    assert (result.status, result.observed) == ("fail", None)


def test_volume_reports_missing_and_thin_hours():
    rows = [(T0, 5), (T0 + timedelta(hours=1), 5), (T0 + timedelta(hours=3), 2)]
    result = volume(CannedConn(rows), "core.fct_orders", "placed_at", T0, T0 + timedelta(hours=4), 3)
    assert result.status == "fail"
    assert result.observed == 0
    assert result.details["empty_hours"] == ["2026-07-01T02:00:00+00:00"]
    assert result.details["low_hours"] == ["2026-07-01T03:00:00+00:00"]


def test_volume_ok_when_every_hour_meets_the_minimum():
    rows = [(T0 + timedelta(hours=h), 3 + h) for h in range(3)]
    result = volume(CannedConn(rows), "core.fct_orders", "placed_at", T0, T0 + timedelta(hours=3), 3)
    assert (result.status, result.observed) == ("ok", 3)


def test_emit_skips_ok_results_and_returns_new_alert_count():
    conn = AlertConn()
    ok = CheckResult("missing", "ok", 0.0, 0.1, {})
    assert emit([ok, failing()], source="orders_hourly", interval_start=T0, conn=conn) == 1
    assert [p[0] for p in conn.inserted] == ["orders_hourly:freshness:2026-07-01T00:00:00+00:00"]


def test_emit_twice_for_same_check_and_interval_is_one_alert():
    conn = AlertConn()
    first = emit([failing()], source="orders_hourly", interval_start=T0, conn=conn)
    again = emit([failing()], source="orders_hourly", interval_start=T0, conn=conn)
    later = emit([failing()], source="orders_hourly", interval_start=T0 + timedelta(hours=1), conn=conn)
    assert (first, again, later) == (1, 0, 1)


def test_emit_logs_one_json_line_per_new_alert(caplog):
    caplog.set_level(logging.INFO, logger="obskit")
    emit([failing()], source="orders_hourly", interval_start=T0, conn=AlertConn())
    line = json.loads(caplog.records[0].getMessage())
    assert line["source"] == "orders_hourly" and line["check"] == "freshness" and line["status"] == "fail"


def test_webhook_down_is_logged_and_does_not_raise(caplog):
    caplog.set_level(logging.INFO, logger="obskit")
    count = emit([failing()], source="s", interval_start=T0, webhook_url="http://127.0.0.1:9/hook")
    assert count == 1
    assert any("webhook" in r.getMessage() and r.levelno == logging.ERROR for r in caplog.records)


def test_webhook_receives_the_alert_as_json():
    received = []

    class Hook(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Hook)
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/h"
    emit([failing()], source="s", interval_start=T0, webhook_url=url)
    thread.join(5)
    server.server_close()
    assert received[0]["check"] == "freshness" and received[0]["observed"] == 3.0


def test_webhook_is_skipped_for_a_deduplicated_alert():
    conn = AlertConn()
    emit([failing()], source="s", interval_start=T0, conn=conn)
    assert emit([failing()], source="s", interval_start=T0, conn=conn, webhook_url="http://127.0.0.1:9/h") == 0


@pytest.mark.parametrize("status", ["warn", "fail"])
def test_emit_stores_status_as_severity(status):
    conn = AlertConn()
    emit([CheckResult("missing", status, 0.5, 0.1, {})], source="s", interval_start=T0, conn=conn)
    assert status in conn.inserted[0]
