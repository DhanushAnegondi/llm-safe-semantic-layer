import hashlib
from pathlib import Path

from foodflow.sources import osm


def quotas(counts: dict[str, int], total: int, min_nodes: int = 5) -> dict[str, int]:
    kept = {c: n for c, n in counts.items() if n >= min_nodes}
    exact = {c: total * n / sum(kept.values()) for c, n in kept.items()}
    out = {c: max(1, min(kept[c], int(e))) for c, e in exact.items()}
    by_remainder = sorted(exact, key=lambda c: (int(exact[c]) - exact[c], c))
    for c in by_remainder[: max(total - sum(out.values()), 0)]:
        out[c] = min(kept[c], out[c] + 1)
    return out


def rank(osm_id: int) -> str:
    return hashlib.sha256(str(osm_id).encode()).hexdigest()


def sample_restaurants(osm_response: Path, per_cuisine: dict[str, int]) -> list[int]:
    ids: dict[str, list[int]] = {}
    for row in osm.parse(osm_response):
        ids.setdefault(osm.cuisine_of(row["cuisine"]), []).append(row["osm_id"])
    return sorted(i for c, q in per_cuisine.items() for i in sorted(ids.get(c, []), key=rank)[:q])
