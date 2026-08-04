"""Data governance: dataset SLAs, data-quality checks, and the privacy model.

Covers three role responsibilities: define/manage SLAs for owned datasets,
address data-quality issues, and implement the privacy/security model.
"""
from __future__ import annotations

from dataclasses import dataclass


# ---------- SLAs ----------
@dataclass
class DatasetSLA:
    dataset: str
    freshness_hours: float      # max age of latest partition
    min_rows: int               # completeness floor
    max_invalid_pct: float      # validity ceiling


SLAS = [
    DatasetSLA("analytics.fact_events", freshness_hours=6, min_rows=100_000, max_invalid_pct=2.0),
    DatasetSLA("analytics.dim_user", freshness_hours=24, min_rows=5_000, max_invalid_pct=0.5),
]


def evaluate_slas(fact_rows: int, dim_user_rows: int, invalid_pct: float,
                  freshness_hours: float = 1.0) -> dict:
    results = []
    metrics = {"analytics.fact_events": (fact_rows, invalid_pct),
               "analytics.dim_user": (dim_user_rows, 0.0)}
    for sla in SLAS:
        rows, inv = metrics[sla.dataset]
        breaches = []
        if freshness_hours > sla.freshness_hours:
            breaches.append("freshness")
        if rows < sla.min_rows:
            breaches.append("completeness")
        if inv > sla.max_invalid_pct:
            breaches.append("validity")
        results.append({"dataset": sla.dataset, "rows": rows, "invalid_pct": inv,
                        "breaches": breaches, "status": "OK" if not breaches else "BREACH"})
    return {"slas": results, "all_met": all(r["status"] == "OK" for r in results)}


# ---------- Privacy model ----------
PII_FIELDS = {"user_id"}
PRIVACY_POLICY = {
    "user_id": "pseudonymize (md5 surrogate); raw id never lands in analytics schema",
    "country": "retain (coarse geo, not PII on its own)",
    "event_ts": "retain (truncate to minute at collection)",
}
K_ANONYMITY_THRESHOLD = 50   # min cohort size before a segment can be reported


def privacy_review(fact_df) -> dict:
    """Confirm no raw PII leaked into the modeled fact table, and flag any
    reportable segment smaller than the k-anonymity threshold."""
    leaked = [c for c in fact_df.columns if c in PII_FIELDS]
    seg = (fact_df.groupby(["country", "app"]).size()
           if hasattr(fact_df, "groupby") else None)
    small_cohorts = int((seg < K_ANONYMITY_THRESHOLD).sum()) if seg is not None else 0
    return {"raw_pii_columns_in_fact": leaked,
            "pii_leak": bool(leaked),
            "k_anonymity_threshold": K_ANONYMITY_THRESHOLD,
            "segments_below_threshold": small_cohorts,
            "policy": PRIVACY_POLICY}


def data_quality_checks(validation_summary: dict) -> dict:
    """Roll the logging-validator output into governance-level DQ status."""
    invalid_pct = round(100 * validation_summary["invalid"] / validation_summary["events_total"], 2)
    return {"invalid_pct": invalid_pct,
            "top_reasons": dict(list(validation_summary["reason_counts"].items())[:5]),
            "status": "OK" if invalid_pct <= 2.0 else "ATTENTION"}
