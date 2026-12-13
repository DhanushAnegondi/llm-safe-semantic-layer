"""M3.2b step 3a: fix the Auto Ontology subset before any AO run. Writes evals/ao_subset-v2.json.

    uv run python scripts/evidence/m3_2b_subset.py

50 query questions whose golden rows are non-empty (an empty month is not a numeric test), stratified by first
tag with largest-remainder allocation, seeded. Unit rule per question, declared here before the run: a question
whose metrics are all usd_cents accepts AO numbers in cents or in dollars (scale 1 or 100); any other question
accepts them as they are (scale 1).
"""
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

import yaml

SEED = 20261213
SIZE = 50
golden = json.loads(Path("evals/golden_rows-live.json").read_text())
units = {m["name"]: m["unit"] for m in yaml.safe_load(Path("semantic/metrics.yaml").read_text())["metrics"]}
pool = [q for q in map(json.loads, Path("evals/golden_questions.jsonl").read_text().splitlines())
        if q["id"] in golden["rows"] and q["id"] not in golden["empty_or_null"]]
strata = defaultdict(list)
for q in pool:
    strata[q["tags"][0]].append(q)
quota = {t: SIZE * len(qs) / len(pool) for t, qs in strata.items()}
take = {t: int(v) for t, v in quota.items()}
for t in sorted(quota, key=lambda t: (int(quota[t]) - quota[t], t))[: SIZE - sum(take.values())]:
    take[t] += 1
rng = random.Random(SEED)
picked = sorted(q["id"] for t in sorted(strata) for q in rng.sample(strata[t], take[t]))
by_id = {q["id"]: q for q in pool}
money = {i for i in picked if all(units[m] == "usd_cents" for m in by_id[i]["expected"]["spec"]["metrics"])}
out = {"seed": SEED, "size": len(picked), "pool": len(pool),
       "strata": {t: [take[t], len(strata[t])] for t in sorted(strata)},
       "golden_rows_sha256": hashlib.sha256(Path("evals/golden_rows-live.json").read_bytes()).hexdigest(),
       "questions": [{"id": i, "question": by_id[i]["question"], "tag": by_id[i]["tags"][0],
                      "scales": [1, 100] if i in money else [1]} for i in picked]}
Path("evals/ao_subset-v2.json").write_text(json.dumps(out, indent=1) + "\n")
print(json.dumps({k: out[k] for k in ("seed", "size", "pool", "strata")}), " ".join(picked))
