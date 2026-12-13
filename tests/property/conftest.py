from pathlib import Path

import psycopg
import pytest

from semlayer.catalog import load_catalog
from semlayer.compiler import compile
from semlayer.spec import from_json

FIXTURE = Path(__file__).resolve().parents[1] / "unit" / "fixtures" / "semantic"


@pytest.fixture(scope="module")
def run(frozen):
    catalog = load_catalog(FIXTURE)
    with psycopg.connect(frozen, autocommit=True) as conn:
        def execute(obj: dict) -> list[dict]:
            cursor = conn.execute(compile(from_json(obj), catalog).sql)
            names = [c.name for c in cursor.description]
            return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]

        yield execute

