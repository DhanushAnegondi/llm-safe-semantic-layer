import json
import stat
from datetime import UTC, datetime

import httpx
import pytest

from semlayer.ontology.client import AOClient, is_ready, mint_token

T0 = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


def status(running, success, failure=None, calculated=True):
    return {"calculated": calculated, "running": running, "last_success_at": success, "last_failure_at": failure}


@pytest.mark.parametrize(
    ("body", "ready"),
    [
        (status(False, "2026-12-12T10:05:00Z"), True),
        (status(False, "2026-12-12T10:05:00"), True),  # no offset: read as UTC
        (status(True, "2026-12-12T10:05:00Z"), False),
        (status(False, "2026-12-12T09:00:00Z"), False),  # last success predates enabling: stale
        (status(False, None), False),
        (status(False, "2026-12-12T10:05:00Z", "2026-12-12T10:06:00Z"), False),
        (status(False, "2026-12-12T10:05:00Z", calculated=False), False),
    ],
)
def test_ready_only_after_a_success_newer_than_t0(body, ready):
    assert is_ready(body, T0) is ready


def test_mint_token_signs_in_then_writes_token_0600(tmp_path):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("origin"), request.headers.get("cookie")))
        if request.url.path == "/api/auth/sign-in/email":
            assert json.loads(request.content) == {"email": "a@x.io", "password": "pw"}
            cookie = {"set-cookie": "better-auth.session_token=s1; Path=/"}
            return httpx.Response(200, json={"user": {}}, headers=cookie)
        assert json.loads(request.content) == {"name": "semlayer"}
        return httpx.Response(201, json={"id": "k1", "name": "semlayer", "token": "auto_ontology_secret"})

    token_file = tmp_path / "secrets" / "ao_token"
    mint_token("http://localhost:3000", "a@x.io", "pw", token_file, transport=httpx.MockTransport(handler))

    assert seen == [
        ("POST", "/api/auth/sign-in/email", "http://localhost:3000", None),
        ("POST", "/api/api-tokens", "http://localhost:3000", "better-auth.session_token=s1"),
    ]
    assert token_file.read_text() == "auto_ontology_secret"
    assert stat.S_IMODE(token_file.stat().st_mode) == 0o600


def test_mint_token_fails_closed_on_bad_sign_in(tmp_path):
    transport = httpx.MockTransport(lambda r: httpx.Response(401, json={"message": "Invalid email or password"}))
    with pytest.raises(httpx.HTTPStatusError):
        mint_token("http://localhost:3000", "a@x.io", "bad", tmp_path / "t", transport=transport)
    assert not (tmp_path / "t").exists()


def test_client_sends_token_and_reads_database_id_and_export():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path, request.headers["x-api-key"], request.content))
        if request.url.path == "/api/datasources/dbs":
            return httpx.Response(200, json={"data": [{"id": "d1", "name": "other"}, {"id": "d2", "name": "warehouse"}],
                                             "count": 2})
        return httpx.Response(200, text="version: 0.3.0.dev0\n", headers={"content-type": "application/x-yaml"})

    client = AOClient("http://ao:3000", "tok", transport=httpx.MockTransport(handler))
    assert client.database_id("warehouse") == "d2"
    assert client.export_ossie(["d2"]) == "version: 0.3.0.dev0\n"
    assert json.loads(calls[1][3]) == {"databases": ["d2"], "format": "ossie", "include_ontology": False}
    assert {c[2] for c in calls} == {"tok"}
    with pytest.raises(LookupError):
        client.database_id("missing")


def test_ensure_connection_tests_then_creates_and_tolerates_existing():
    paths = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        body = json.loads(request.content)["connection"]
        assert body == {"type": "postgresql", "host": "postgres", "database": "warehouse", "user": "ontology_reader",
                        "password": "pw", "schemas": ["core"]}
        if request.url.path == "/api/connections/test":
            return httpx.Response(200, json={"success": True, "schemas": ["core"]})
        return httpx.Response(422, json={"detail": "A connection for database 'warehouse' already exists"})

    client = AOClient("http://ao:3000", "tok", transport=httpx.MockTransport(handler))
    assert client.ensure_connection("postgres", "warehouse", "ontology_reader", "pw", ["core"]) == "warehouse"
    assert paths == ["/api/connections/test", "/api/connections"]
