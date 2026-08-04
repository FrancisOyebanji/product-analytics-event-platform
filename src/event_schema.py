"""Event logging framework — schema registry + validator.

The heart of a Product Analytics data platform: every client event must conform
to a registered schema before it enters the warehouse. This module defines the
schemas, validates a raw event stream against them, and produces a logging-quality
report (valid / invalid-with-reason / unknown-event) so logging regressions are
caught at ingest instead of corrupting downstream metrics.

This is the "design logging solutions / improve the efficacy of logging data /
triage issues" responsibility, implemented as code.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class FieldSpec:
    name: str
    type: str                       # 'str' | 'int' | 'float' | 'bool' | 'ts'
    required: bool = True
    pii: bool = False               # drives the privacy/masking policy
    allowed: list | None = None     # enum constraint


@dataclass
class EventSchema:
    name: str
    version: int
    fields: list[FieldSpec]

    def field_map(self) -> dict[str, FieldSpec]:
        return {f.name: f for f in self.fields}


# Common envelope fields every event carries.
BASE_FIELDS = [
    FieldSpec("event_id", "str"),
    FieldSpec("user_id", "str", pii=True),
    FieldSpec("session_id", "str"),
    FieldSpec("event_ts", "ts"),
    FieldSpec("surface", "str", allowed=["feed", "reels", "stories", "messenger", "search"]),
    FieldSpec("app", "str", allowed=["facebook", "instagram", "threads", "messenger"]),
    FieldSpec("country", "str", pii=False),
]

# Event-type-specific schemas (registry).
REGISTRY: dict[str, EventSchema] = {
    "session_start": EventSchema("session_start", 1, BASE_FIELDS + [
        FieldSpec("device", "str", allowed=["ios", "android", "web"])]),
    "impression": EventSchema("impression", 2, BASE_FIELDS + [
        FieldSpec("content_id", "str"),
        FieldSpec("position", "int"),
        FieldSpec("content_type", "str", allowed=["post", "reel", "ad", "story"])]),
    "engagement": EventSchema("engagement", 3, BASE_FIELDS + [
        FieldSpec("content_id", "str"),
        FieldSpec("action", "str", allowed=["like", "comment", "share", "save", "click"])]),
    "post_create": EventSchema("post_create", 1, BASE_FIELDS + [
        FieldSpec("content_id", "str"),
        FieldSpec("has_media", "bool")]),
}

_PY = {"str": str, "int": int, "float": (int, float), "bool": bool, "ts": str}


def _type_ok(value: Any, t: str) -> bool:
    if t == "ts":
        return isinstance(value, str) and len(value) >= 10 and value[4] == "-"
    return isinstance(value, _PY[t]) and not (t != "bool" and isinstance(value, bool))


def validate_event(event: dict) -> tuple[bool, list[str]]:
    """Return (is_valid, reasons). A single event validated against its schema."""
    etype = event.get("event_type")
    if etype not in REGISTRY:
        return False, [f"unknown_event_type:{etype}"]
    schema = REGISTRY[etype]
    reasons = []
    fmap = schema.field_map()
    for spec in schema.fields:
        if spec.name not in event or event[spec.name] in (None, ""):
            if spec.required:
                reasons.append(f"missing_required:{spec.name}")
            continue
        val = event[spec.name]
        if not _type_ok(val, spec.type):
            reasons.append(f"bad_type:{spec.name}")
        if spec.allowed is not None and val not in spec.allowed:
            reasons.append(f"invalid_enum:{spec.name}={val}")
    extra = set(event) - set(fmap) - {"event_type"}
    if extra:
        reasons.append(f"unexpected_fields:{sorted(extra)}")
    return (len(reasons) == 0), reasons


def validate_stream(events: list[dict]) -> dict:
    """Validate a batch and summarize logging quality."""
    valid, invalid = [], []
    reason_counts: dict[str, int] = {}
    for e in events:
        ok, reasons = validate_event(e)
        (valid if ok else invalid).append(e)
        for r in reasons:
            key = r.split(":")[0]
            reason_counts[key] = reason_counts.get(key, 0) + 1
    total = len(events)
    return {
        "events_total": total,
        "valid": len(valid),
        "invalid": len(invalid),
        "logging_quality_pct": round(100 * len(valid) / total, 2) if total else 0.0,
        "reason_counts": dict(sorted(reason_counts.items(), key=lambda kv: -kv[1])),
        "_valid_events": valid,
    }


def pii_fields() -> set[str]:
    return {f.name for s in REGISTRY.values() for f in s.fields if f.pii}
