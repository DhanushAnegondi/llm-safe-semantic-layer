import contextlib
import json
import sys
import types
from datetime import date
from pathlib import Path

import psycopg
import pytest
import yaml

from semlayer import cli
from semlayer.ontology import client as ao
from semlayer.ontology import verify as ver
from semlayer.ontology.certify import digest
from semlayer.ontology.verify import Verdict, VerifyReport

OSSIE = Path(__file__).parents[1] / "fixtures" / "ossie" / "foodflow.ossie.yaml"
DRAFT = {
    "name": "orders", "table": "core.fct_orders", "entity": "orders", "primary_key": ["order_id"], "owner": "",
    "status": "draft", "version": 0, "origin": "auto-ontology", "origin_reason": None, "description": "Orders",
    "relationships": [
        {"name": "delivery_zone", "column": "delivery_zone_id", "to": "zones", "cardinality": None},
        {"name": "courier", "column": "customer_id", "to": "couriers", "cardinality": None},
    ],
    "dimensions": [], "measures": [],
}


@pytest.fixture
def connects(monkeypatch):
    dsns = []

    def connect(dsn, **kwargs):
        dsns.append(dsn)
        return contextlib.nullcontext("conn")

    monkeypatch.setattr(psycopg, "connect", connect)
    monkeypatch.setenv("WH_LOADER_DSN", "postgresql://loader@db/warehouse")
    return dsns


def drafts_dir(tmp_path: Path, verdicts: list[Verdict]) -> Path:
    d = tmp_path / "drafts"
    d.mkdir()
    (d / "orders.yaml").write_text(yaml.safe_dump(DRAFT, sort_keys=False))
    report = {"verdicts": [vars(v) for v in verdicts], "summary": {}, "drafts_sha256": {"orders.yaml":
                                                                                        digest(d / "orders.yaml")}}
    (d / "verify_report.json").write_text(json.dumps(report))
    return d


def test_ontology_token_mints_from_env_and_never_prints_the_password(monkeypatch, capsys, tmp_path):
    calls = []
    monkeypatch.setattr(ao, "mint_token", lambda *args: calls.append(args))
    monkeypatch.setenv("AUTO_ONTOLOGY_ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("AUTO_ONTOLOGY_ADMIN_PASSWORD", "pw-not-printed")
    monkeypatch.setenv("AO_API_URL", "http://ao:3000")
    monkeypatch.setenv("AO_TOKEN_FILE", str(tmp_path / "tok"))

    cli.main(["ontology", "token"])

    assert calls == [("http://ao:3000", "admin@example.com", "pw-not-printed", tmp_path / "tok")]
    assert "pw-not-printed" not in capsys.readouterr().out


def test_ontology_refresh_registers_the_warehouse_then_refreshes_into_the_day_dir(monkeypatch, connects, tmp_path):
    seen = []

    class FakeClient:
        def __init__(self, url, token):
            seen.append(("client", url, token))

        def ensure_connection(self, *args):
            seen.append(("connection", *args))

    def fake_refresh(client, conn, out_dir, day, ref_dir):
        seen.append(("refresh", conn, out_dir, day, ref_dir))
        return VerifyReport((), {"accepted": 2, "rejected": 1})

    (tmp_path / "tok").write_text("tok-1\n")
    monkeypatch.setattr(ao, "AOClient", FakeClient)
    monkeypatch.setattr(ao, "refresh", fake_refresh)
    monkeypatch.setenv("AO_API_URL", "http://ao:3000")
    monkeypatch.setenv("AO_TOKEN_FILE", str(tmp_path / "tok"))
    monkeypatch.setenv("WH_ONTOLOGY_PASSWORD", "ro-pw")
    monkeypatch.setenv("SEMANTIC_DIR", str(tmp_path / "semantic"))

    cli.main(["ontology", "refresh", "--out", str(tmp_path / "drafts"), "--day", "2026-12-12"])

    assert seen == [("client", "http://ao:3000", "tok-1"),
                    ("connection", "postgres", "warehouse", "ontology_reader", "ro-pw", ["core"]),
                    ("refresh", "conn", tmp_path / "drafts", date(2026, 12, 12),
                     tmp_path / "semantic" / "golden" / "reference")]
    assert connects == ["postgresql://loader@db/warehouse"]


def test_ontology_convert_writes_drafts_and_reports_unconvertible_objects(capsys, tmp_path):
    cli.main(["ontology", "convert", str(OSSIE), "--out", str(tmp_path)])

    assert {"orders.yaml", "refunds.yaml", "metrics.yaml"} <= {p.name for p in tmp_path.iterdir()}
    assert {m["name"] for m in yaml.safe_load((tmp_path / "metrics.yaml").read_text())["metrics"]} == {
        "gmv", "revenue", "refund_amount"}
    assert yaml.safe_load((tmp_path / "orders.yaml").read_text())["status"] == "draft"
    out = json.loads(capsys.readouterr().out)
    assert sorted(out["rejected"]) == ["avg_basket", "orders.net_subtotal", "orders_by_status"]


def test_verify_export_writes_report_with_digests_of_the_drafts(monkeypatch, connects, capsys,
                                                                             tmp_path):
    rejected = Verdict("relationship", "orders.courier", "rejected", "orphans", {"orphans": 7})
    monkeypatch.setattr(ao, "verify", lambda models, metrics, conn, certified, ref: VerifyReport(
        (rejected,), {"accepted": 0, "rejected": 1}))
    monkeypatch.setenv("SEMANTIC_DIR", str(tmp_path / "semantic"))

    cli.main(["verify", str(OSSIE), "--out", str(tmp_path / "d")])  # rejected drafts are the report, not a failure

    report = json.loads((tmp_path / "d" / "verify_report.json").read_text())
    assert report["drafts_sha256"]["orders.yaml"] == digest(tmp_path / "d" / "orders.yaml")
    assert "export.ossie.yaml" not in report["drafts_sha256"]
    assert {(v["name"], v["reason"]) for v in report["verdicts"]} >= {("orders.courier", "orphans"),
                                                                      ("avg_basket", "unconvertible_sql")}
    assert json.loads(capsys.readouterr().out)["summary"]["rejected"] == 4  # 1 from verify + 3 unconvertible


def test_verify_certified_exits_1_only_when_a_certified_object_is_rejected(monkeypatch, connects, capsys,
                                                                          tmp_path):
    calls = []
    monkeypatch.setitem(sys.modules, "semlayer.catalog",
                        types.SimpleNamespace(load_catalog=lambda path: f"catalog:{path}"))
    monkeypatch.setattr(ver, "verify_certified", lambda conn, catalog, ref: calls.append((conn, catalog, ref))
                        or VerifyReport((Verdict("key", "orders", "accepted", None, {}),), {"accepted": 1,
                                                                                              "rejected": 0}))
    monkeypatch.setenv("SEMANTIC_DIR", str(tmp_path))

    cli.main(["verify", "--certified"])

    assert calls == [("conn", f"catalog:{tmp_path}", tmp_path / "golden" / "reference")]
    assert json.loads(capsys.readouterr().out)["summary"] == {"accepted": 1, "rejected": 0}
    monkeypatch.setattr(ver, "verify_certified", lambda *a: VerifyReport((), {"accepted": 0, "rejected": 1}))
    with pytest.raises(SystemExit) as exc:
        cli.main(["verify", "--certified"])
    assert exc.value.code == 1


def test_verify_needs_an_export_or_certified():
    with pytest.raises(SystemExit) as exc:
        cli.main(["verify"])
    assert exc.value.code == 2


def test_certify_writes_only_accepted_parts_of_a_verified_model(monkeypatch, capsys, tmp_path):
    d = drafts_dir(tmp_path, [Verdict("key", "orders", "accepted", None, {"constraint": "fct_orders_pkey"}),
                              Verdict("relationship", "orders.delivery_zone", "accepted", None,
                                      {"cardinality": "many_to_one"}),
                              Verdict("relationship", "orders.courier", "rejected", "orphans", {"orphans": 7})])
    monkeypatch.setenv("SEMANTIC_DIR", str(tmp_path / "semantic"))

    cli.main(["certify", "model:orders", "--owner", "ops", "--drafts", str(d)])

    doc = yaml.safe_load((tmp_path / "semantic" / "models" / "orders.yaml").read_text())
    assert (doc["status"], doc["owner"], doc["version"], doc["origin"]) == ("certified", "ops", 1, "auto-ontology")
    assert doc["relationships"] == [{"name": "delivery_zone", "column": "delivery_zone_id", "to": "zones",
                                     "cardinality": "many_to_one"}]
    assert str(tmp_path / "semantic" / "models" / "orders.yaml") in capsys.readouterr().out


def test_certify_refuses_a_rejected_object_with_exit_1_and_writes_nothing(monkeypatch, capsys, tmp_path):
    d = drafts_dir(tmp_path, [Verdict("key", "orders", "rejected", "no_constraint", {})])
    monkeypatch.setenv("SEMANTIC_DIR", str(tmp_path / "semantic"))

    with pytest.raises(SystemExit) as exc:
        cli.main(["certify", "model:orders", "--owner", "ops", "--drafts", str(d)])

    assert exc.value.code == 1
    assert "no_constraint" in capsys.readouterr().err
    assert not (tmp_path / "semantic").exists()
