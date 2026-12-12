import hashlib
from pathlib import Path

import yaml

from semlayer.ontology.verify import VerifyReport


class CertifyRefused(RuntimeError):
    pass


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path) -> dict | list | None:
    return yaml.safe_load(path.read_text()) if path.exists() else None


def verified_draft(report: VerifyReport, path: Path) -> dict:
    if not path.exists() or report.drafts_sha256.get(path.name) != digest(path):
        raise CertifyRefused(f"{path.name} is missing or changed since it was verified; rerun verify")
    return load(path)


def refuse_human(object_ref: str, old: dict) -> None:
    if old.get("origin") == "human":
        raise CertifyRefused(f"{object_ref} is human-origin in semantic/: edit it by hand")


def certify(object_ref: str, report: VerifyReport, drafts_dir: Path, semantic_dir: Path, owner: str,
            reference_sql_dir: Path, reviewed_by: str | None = None, origin_reason: str | None = None) -> Path:
    kind, name = object_ref.split(":", 1)
    verdicts = {(v.object_kind, v.name): v for v in report.verdicts}
    verdict = verdicts.get(("key" if kind == "model" else kind, name))
    if verdict is None or verdict.verdict == "rejected":
        raise CertifyRefused(f"{object_ref}: {verdict.reason if verdict else 'no verdict'}")
    if verdict.verdict == "agrees":
        raise CertifyRefused(f"{object_ref} is already certified")
    if verdict.verdict == "proposed" and not (reviewed_by and origin_reason):
        raise CertifyRefused(f"{object_ref} is proposed: needs --reviewed-by and --origin-reason")
    stamp = {"status": "certified", "origin": "auto-ontology", "owner": owner}

    if kind == "metric":
        values = load(reference_sql_dir.parent / "values.yaml") or []
        if not (reference_sql_dir / f"{name}.sql").exists() or not any(r.get("metric") == name for r in values):
            raise CertifyRefused(f"{object_ref}: needs reference SQL and a values.yaml row")
        path = semantic_dir / "metrics.yaml"
        doc = load(path) or {"metrics": []}
        old = next((m for m in doc["metrics"] if m["name"] == name), {})
        refuse_human(object_ref, old)
        draft = next(m for m in verified_draft(report, drafts_dir / "metrics.yaml")["metrics"] if m["name"] == name)
        doc["metrics"] = [m for m in doc["metrics"] if m["name"] != name] + [
            draft | stamp | {"version": old.get("version", 0) + 1}]
    elif kind == "model":
        path = semantic_dir / "models" / f"{name}.yaml"
        old = load(path) or {}
        refuse_human(object_ref, old)
        draft = verified_draft(report, drafts_dir / f"{name}.yaml")

        def accepted(kind_: str, obj_name: str) -> dict | None:
            v = verdicts.get((kind_, obj_name))
            return v.evidence if v and v.verdict == "accepted" else None

        rels = [r | {"cardinality": ev["cardinality"]} for r in draft["relationships"]
                if (ev := accepted("relationship", f"{name}.{r['name']}"))]
        measures = {v.evidence["measure"] for v in report.verdicts if v.object_kind == "metric"
                    and v.verdict == "accepted"}
        doc = draft | stamp | {"version": old.get("version", 0) + 1, "relationships": rels,
                               "measures": [m for m in draft["measures"] if f"{name}.{m['name']}" in measures]}
    else:
        model, rel_name = name.split(".", 1)
        path = semantic_dir / "models" / f"{model}.yaml"
        doc = load(path)
        if doc is None:
            raise CertifyRefused(f"{object_ref}: certify model:{model} first")
        rel = next(r for r in verified_draft(report, drafts_dir / f"{model}.yaml")["relationships"]
                   if r["name"] == rel_name)
        doc |= {"version": doc["version"] + 1, "relationships": [
            r for r in doc["relationships"] if r["name"] != rel_name] + [rel | {
                "cardinality": verdict.evidence["cardinality"]}]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(doc, sort_keys=False))
    return path
