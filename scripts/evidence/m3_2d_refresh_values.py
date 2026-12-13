"""M3.2d step 1: rebuild ops.dimension_values from the retyped semantic/ (categorical dimensions only).

Run from the repo root on the host:
    uv run --env-file .env python scripts/evidence/m3_2d_refresh_values.py > docs/evidence/m3.2d-values.log 2>&1
"""
import os
import subprocess
from pathlib import Path

import psycopg

from semlayer.catalog import load_catalog
from semlayer.selector.values import refresh_value_index

COUNTS = "select count(distinct dimension), count(*) from ops.dimension_values"

print("commit", subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip())
catalog = load_catalog(Path("semantic"))
print("catalog", catalog.definitions_version)
with psycopg.connect(os.environ["WH_LOADER_DSN_HOST"]) as conn:
    print("before: dimensions, values", *conn.execute(COUNTS).fetchone())
    print("inserted", refresh_value_index(conn, catalog))
    print("after: dimensions, values", *conn.execute(COUNTS).fetchone())
    for row in conn.execute("select dimension, count(*) from ops.dimension_values group by 1 order by 1"):
        print("dimension_values", *row)
