import json
import sys
import types
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest

from semlayer import cli


def fake_module(monkeypatch, name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    monkeypatch.setitem(sys.modules, name, module)


@dataclass(frozen=True)
class FakeAnswer:
    columns: list[str]
    rows: list[tuple]
    caller_role: str
    data_as_of: datetime


def test_ask_requires_a_role():
    assert cli.build_parser().parse_args(["ask", "gmv by week", "--role", "admin"]).role == "admin"
    with pytest.raises(SystemExit) as exc:
        cli.build_parser().parse_args(["ask", "gmv by week"])
    assert exc.value.code == 2


def test_ask_passes_the_asserted_role_and_prints_the_stamped_answer(monkeypatch, capsys):
    calls = []

    def fake_ask(question, caller_role, catalog, client, model, dsn):
        calls.append((question, caller_role, catalog, model, dsn, client.timeout, client.max_retries))
        return FakeAnswer(["gmv"], [(100,)], caller_role, datetime(2026, 12, 1, 2, tzinfo=UTC))

    fake_module(monkeypatch, "semlayer.catalog", load_catalog=lambda path: f"catalog:{path}")
    fake_module(monkeypatch, "semlayer.runner", ask=fake_ask)
    monkeypatch.setenv("SEMANTIC_DIR", "semantic")
    monkeypatch.setenv("WH_RUNNER_DSN", "postgresql://runner@db/wh")
    monkeypatch.setenv("SELECTOR_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    cli.main(["ask", "gmv by week", "--role", "analyst_northeast"])
    assert calls == [("gmv by week", "analyst_northeast", "catalog:semantic", "claude-haiku-5-5",
                      "postgresql://runner@db/wh", 30, 0)]
    out = json.loads(capsys.readouterr().out)
    assert out == {"columns": ["gmv"], "rows": [[100]], "caller_role": "analyst_northeast",
                   "data_as_of": "2026-12-01 02:00:00+00:00"}


@pytest.mark.parametrize("action, code", [("ask_back", 3), ("rejected", 1)])
def test_ask_exits_non_zero_without_an_answer(monkeypatch, capsys, action, code):
    from semlayer.selector.select import Selection

    fake_module(monkeypatch, "semlayer.catalog", load_catalog=lambda path: "catalog")
    fake_module(monkeypatch, "semlayer.runner", ask=lambda *args: Selection(action, None, "why", 1, {}))
    monkeypatch.setenv("WH_RUNNER_DSN", "postgresql://runner@db/wh")
    monkeypatch.setenv("SELECTOR_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with pytest.raises(SystemExit) as exc:
        cli.main(["ask", "gmv", "--role", "admin"])
    assert exc.value.code == code and json.loads(capsys.readouterr().out)["action"] == action


def test_semlayer_console_script_is_declared():
    import tomllib
    from pathlib import Path

    project = tomllib.loads((Path(__file__).parents[2] / "pyproject.toml").read_text())
    assert project["project"]["scripts"]["semlayer"] == "semlayer.cli:main"
