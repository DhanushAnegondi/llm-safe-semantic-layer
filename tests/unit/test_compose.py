import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
ENV = dict(line.split("=", 1) for line in (ROOT / ".env.example").read_text().splitlines()
           if "=" in line and not line.startswith("#"))


def resolve(value: str) -> str:
    return re.sub(r"\$\{(\w+)(:-[^}]*)?\}", lambda m: ENV.get(m.group(1), ""), value)


def test_every_airflow_dir_and_file_path_sits_on_a_mounted_volume():
    scheduler = yaml.safe_load((ROOT / "docker-compose.yml").read_text())["services"]["airflow-scheduler"]
    mounts = [resolve(v.split(":")[1]) for v in scheduler["volumes"]]
    paths = {k: resolve(str(v)) for k, v in scheduler["environment"].items() if k.endswith(("_DIR", "_FILE"))}
    unmounted = {k: p for k, p in paths.items() if not any(p == m or p.startswith(m + "/") for m in mounts)}
    assert unmounted == {}
