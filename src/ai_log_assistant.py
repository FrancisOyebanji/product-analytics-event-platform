"""AI-assisted logging workflow — with a responsible-AI review.

Two capabilities that map to the preferred qualification "integrate AI tools to
optimize/redesign workflows" and "responsible, ethical AI practices":

  1. infer_schema         : auto-propose an event schema from a sample of raw logs
                            (accelerates onboarding a new event type — the tedious
                            part of logging work).
  2. detect_volume_drift  : statistical anomaly detection on per-day event volume
                            per event type (surfaces logging regressions early).

  3. responsible_ai_review: before acting on a drift alert, check the anomaly is
                            not concentrated in a single country/segment in a way
                            that would bias downstream metrics or flag a protected
                            group — a bias/quality gate on the AI output itself.
"""
from __future__ import annotations

import statistics
from collections import Counter, defaultdict


def infer_schema(sample_events: list[dict], required_frac: float = 0.98) -> dict:
    """Propose a schema (field -> inferred type + required?) from sample logs."""
    if not sample_events:
        return {}
    n = len(sample_events)
    presence = Counter()
    types = defaultdict(Counter)
    for e in sample_events:
        for k, v in e.items():
            if k == "event_type":
                continue
            presence[k] += 1
            t = ("bool" if isinstance(v, bool) else "int" if isinstance(v, int)
                 else "float" if isinstance(v, float) else "ts"
                 if (isinstance(v, str) and len(v) >= 10 and v[4:5] == "-") else "str")
            types[k][t] += 1
    proposed = {}
    for field, cnt in presence.items():
        proposed[field] = {"type": types[field].most_common(1)[0][0],
                           "required": (cnt / n) >= required_frac,
                           "presence_pct": round(100 * cnt / n, 1)}
    return proposed


def detect_volume_drift(daily_counts: dict[str, list[float]], z_threshold: float = 3.0) -> dict:
    """Per-event-type volume anomaly detection via robust z-score (MAD-based).

    Scans the full series (backfill anomaly scan) and reports each day whose
    volume deviates >= z_threshold robust-SDs from the median — surfacing logging
    regressions on any partition, not only the latest.
    """
    alerts = []
    w = 3   # centered local window (detrends slow ramps like signup growth)
    for etype, series in daily_counts.items():
        if len(series) < 2 * w + 2:
            continue
        for i, val in enumerate(series):
            lo, hi = max(0, i - w), min(len(series), i + w + 1)
            neighbors = [series[j] for j in range(lo, hi) if j != i]
            base = statistics.median(neighbors)
            mad = statistics.median([abs(x - base) for x in neighbors])
            # Floor MAD at 5% of the baseline so normal day-to-day noise near the
            # series edges isn't amplified into false anomalies.
            mad = max(mad, 0.05 * base, 1.0)
            z = 0.6745 * (val - base) / mad
            if abs(z) >= z_threshold:
                alerts.append({"event_type": etype, "day_index": i, "value": val,
                               "local_baseline": round(base, 1), "robust_z": round(z, 2),
                               "direction": "spike" if z > 0 else "drop"})
    alerts.sort(key=lambda a: -abs(a["robust_z"]))
    return {"alerts": alerts, "n_alerts": len(alerts)}


def responsible_ai_review(alert_segment_counts: dict[str, int], total: int) -> dict:
    """Bias/quality gate on a drift alert: if >70% of the anomalous events come
    from one country/segment, hold the auto-remediation and require human review
    (avoid an automated action that disproportionately affects one group)."""
    if not total:
        return {"safe_to_automate": True, "reason": "no anomalous events"}
    top_seg, top_n = max(alert_segment_counts.items(), key=lambda kv: kv[1])
    concentration = top_n / total
    safe = concentration <= 0.70
    return {
        "safe_to_automate": bool(safe),
        "top_segment": top_seg,
        "concentration_pct": round(100 * concentration, 1),
        "reason": ("distributed — safe to auto-remediate" if safe else
                   f"{top_seg} accounts for {concentration:.0%} of anomalies — route to human review"),
    }
