import os

import psycopg
from psycopg import sql

ROLES = {
    "loader": "WH_LOADER_PASSWORD",
    "semlayer_runner": "WH_RUNNER_PASSWORD",
    "ontology_reader": "WH_ONTOLOGY_PASSWORD",
    "sim_reader": "WH_SIM_PASSWORD",
}

with psycopg.connect(os.environ["MIGRATE_DSN_HOST"], autocommit=True) as conn:
    for role, name in ROLES.items():
        conn.execute(sql.SQL("alter role {} password {}").format(sql.Identifier(role), sql.Literal(os.environ[name])))
        print("synced", role)
