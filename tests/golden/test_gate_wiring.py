import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_golden_gate_runs_against_the_certified_catalog():
    script = (ROOT / "scripts/ci/golden.sh").read_text()
    assert "GOLDEN_CATALOG_DIR=${GOLDEN_CATALOG_DIR:-semantic}" in script


def test_ci_golden_job_does_not_override_the_catalog():
    job = re.search(r"\n  golden:\n(.*?)\n  ci-gate:", (ROOT / ".github/workflows/ci.yml").read_text(), re.S).group(1)
    assert "GOLDEN_CATALOG_DIR" not in job
