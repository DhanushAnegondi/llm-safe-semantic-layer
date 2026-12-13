import difflib
import hashlib
import json
import logging
import math
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

import anthropic

from semlayer.model import Catalog, JoinGraph, Spec, SpecError, ValueIndex
from semlayer.selector.prompt import system_prompt
from semlayer.selector.schema import output_schema
from semlayer.spec import from_json
from semlayer.validate import validate

log = logging.getLogger(__name__)
USAGE_FIELDS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
RETRYABLE = {408, 409, 429}
MAX_RETRY_AFTER_S = 10.0
ASK_BACK_KINDS = ("ambiguous", "bad_filter_value")


@dataclass(frozen=True)
class Selection:
    action: Literal["query", "ask_back", "rejected"]
    spec: Spec | None
    message: str | None
    attempts: int
    usage: dict
    first_call_valid: bool = False  # call 1's output passed the validator (a model ask_back counts)


def nearest_metrics(text: str, catalog: Catalog, n: int = 3) -> list[str]:
    names = {m.name.replace("_", " "): m.name for m in catalog.metrics.values()}
    names |= {s.lower(): m.name for m in catalog.metrics.values() for s in m.synonyms}
    nearest: list[str] = []
    for match in difflib.get_close_matches(text.lower(), names, n=len(names), cutoff=0):
        if names[match] not in nearest:
            nearest.append(names[match])
    return nearest[:n]


def retry_after_s(exc: anthropic.APIStatusError) -> float | None:
    """A 429 without retry-after is a quota or spend cap: never retried blind."""
    try:
        wait = float(exc.response.headers["retry-after"])
    except (KeyError, ValueError):
        return None
    return wait if 0 <= wait < math.inf else None


def lowercase_names(obj: dict) -> dict:
    """Enum casing is not guaranteed (CL-8); names are lowercase snake_case, filter values are left alone."""
    return {
        **obj,
        "action": obj["action"].lower(),
        "metrics": [m.lower() for m in obj["metrics"]],
        "group_by": [g.lower() for g in obj["group_by"]],
        "filters": [{**f, "dimension": f["dimension"].lower(), "op": f["op"].lower()} for f in obj["filters"]],
        "metric_filters": [{**f, "metric": f["metric"].lower(), "op": f["op"].lower()} for f in obj["metric_filters"]],
        "order_by": [{"field": o["field"].lower(), "direction": o["direction"].lower()} for o in obj["order_by"]],
    }


def select(question: str, catalog: Catalog, graph: JoinGraph, client: anthropic.Anthropic, model: str,
           values: ValueIndex | None, max_tokens: int = 1024) -> Selection:
    system = system_prompt(catalog, graph)
    schema = output_schema(catalog, graph)
    prefix_hash = hashlib.sha256((system + json.dumps(schema)).encode()).hexdigest()[:16]
    today = datetime.now(ZoneInfo("America/Los_Angeles")).date()
    question_text = f"Today is {today}.\n<question>{question.replace('<', '&lt;')}</question>"
    messages: list[dict] = [{"role": "user", "content": question_text}]
    usage = dict.fromkeys(USAGE_FIELDS, 0)
    reason = ""
    for attempt in (1, 2):
        started = time.monotonic()
        try:
            response = client.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=messages,
                output_config={"format": {"type": "json_schema", "schema": schema}, "effort": "low"},
            )
        except anthropic.APIStatusError as exc:
            if exc.status_code not in RETRYABLE and exc.status_code < 500:
                raise
            reason = f"llm_transport: HTTP {exc.status_code}"
            if exc.status_code == 429:
                wait = retry_after_s(exc)
                if attempt == 2 or wait is None or wait > MAX_RETRY_AFTER_S:
                    return Selection("rejected", None, reason, attempt, usage)
                time.sleep(wait)
            continue
        except anthropic.APIConnectionError as exc:
            reason = f"llm_transport: {type(exc).__name__}"
            continue
        for field in USAGE_FIELDS:
            usage[field] += getattr(response.usage, field, None) or 0
        log.info(json.dumps({"event": "llm_call", "request_id": response._request_id, "model": model,
                             "attempt": attempt, "stop": response.stop_reason, "prefix": prefix_hash,
                             "ms": round((time.monotonic() - started) * 1000),
                             **{f: getattr(response.usage, f, None) or 0 for f in USAGE_FIELDS}}))
        if response.stop_reason in ("refusal", "max_tokens"):
            return Selection("rejected", None, "llm_refusal" if response.stop_reason == "refusal" else "llm_truncated",
                             attempt, usage)
        text = next((b.text for b in response.content if b.type == "text"), "")
        try:
            obj = lowercase_names(json.loads(text))
            if obj["action"] == "ask_back" or obj["clarification"]:
                nearest = ", ".join(nearest_metrics(question, catalog))
                return Selection("ask_back", None, f"{obj['clarification'] or 'Please clarify.'} "
                                 f"Closest certified metrics: {nearest}.", attempt, usage, attempt == 1)
            spec = validate(from_json({k: v for k, v in obj.items() if k not in ("action", "clarification")}),
                            catalog, graph, values)
            return Selection("query", spec, None, attempt, usage, attempt == 1)
        except SpecError as exc:
            if exc.kind in ASK_BACK_KINDS:
                return Selection("ask_back", None, f"{exc.message}. Which one: {', '.join(exc.options)}?",
                                 attempt, usage)
            reason = str(exc)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            reason = f"malformed spec: {exc!r}"
        messages = [*messages, {"role": "assistant", "content": text},
                    {"role": "user", "content": f"The validator rejected that spec: {reason}. "
                                                "Return a corrected spec for the same question."}]
    return Selection("rejected", None, reason, 2, usage)
