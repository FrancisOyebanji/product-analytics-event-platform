"""Tests: logging framework, star schema, product metrics, governance, AI assistant."""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


# ---------- logging framework ----------
def test_valid_event_passes():
    from event_schema import validate_event
    ev = {"event_type": "engagement", "event_id": "e1", "user_id": "u1", "session_id": "s1",
          "event_ts": "2025-06-01T00:00:00", "surface": "feed", "app": "instagram",
          "country": "US", "content_id": "c1", "action": "like"}
    ok, reasons = validate_event(ev)
    assert ok, reasons


def test_bad_enum_and_missing_field_caught():
    from event_schema import validate_event
    ev = {"event_type": "engagement", "event_id": "e1", "session_id": "s1",
          "event_ts": "2025-06-01T00:00:00", "surface": "feed", "app": "instagram",
          "country": "US", "content_id": "c1", "action": "explode"}  # bad enum + no user_id
    ok, reasons = validate_event(ev)
    assert not ok
    assert any(r.startswith("missing_required:user_id") for r in reasons)
    assert any(r.startswith("invalid_enum:action") for r in reasons)


def test_unknown_event_type_rejected():
    from event_schema import validate_event
    ok, reasons = validate_event({"event_type": "mystery"})
    assert not ok and reasons[0].startswith("unknown_event_type")


def test_validate_stream_summarizes(tmp_path):
    os.chdir(tmp_path)
    import generate_events
    from event_schema import validate_stream
    generate_events.generate()
    import json
    raw = json.loads(Path("data/raw_events.json").read_text())
    vs = validate_stream(raw)
    assert vs["invalid"] > 0                    # injected defects are caught
    assert 90 < vs["logging_quality_pct"] < 100
    assert "invalid_enum" in vs["reason_counts"]


# ---------- warehouse + product metrics ----------
@pytest.fixture(scope="module")
def report(tmp_path_factory):
    os.chdir(tmp_path_factory.mktemp("pae"))
    (Path.cwd() / "sql").mkdir()
    for f in (ROOT / "sql").glob("*.sql"):
        (Path.cwd() / "sql" / f.name).write_text(f.read_text())
    import run_pipeline
    return run_pipeline.main()


def test_star_schema_built_and_no_raw_pii(report):
    assert report["warehouse"]["fact_rows"] > 100_000
    assert not report["governance"]["privacy"]["pii_leak"]


def test_product_metrics_sane(report):
    pm = report["product_metrics"]
    assert pm["avg_dau"] < pm["mau"]                 # DAU < MAU
    assert 0 < pm["stickiness"] < 1
    assert 0 <= pm["d7_over_d0_retention_pct"] <= 100


def test_funnel_monotone_nonincreasing(report):
    f = report["product_metrics"]["funnel"]
    assert f["with_impression"] >= f["with_engagement"] >= f["with_post"]


# ---------- governance ----------
def test_sla_breach_detected_on_dirty_data(report):
    # The day-18 logging regression pushes invalid% above the validity SLA.
    assert report["governance"]["data_quality"]["invalid_pct"] > 0


def test_sla_logic_flags_low_rows():
    from governance import evaluate_slas
    r = evaluate_slas(fact_rows=10, dim_user_rows=10, invalid_pct=0.0)
    assert not r["all_met"]                          # 10 rows < completeness floor


# ---------- AI assistant ----------
def test_infer_schema_finds_fields():
    from ai_log_assistant import infer_schema
    sample = [{"event_type": "engagement", "user_id": "u1", "action": "like", "content_id": "c1"}] * 10
    schema = infer_schema(sample)
    assert "action" in schema and schema["action"]["required"]


def test_drift_detector_catches_injected_drop(report):
    # generate_events injects a logging regression on day 18 -> valid impression volume drops.
    alerts = report["ai_assistant"]["volume_drift"]["alerts"]
    assert any(a["event_type"] == "impression" and a["direction"] == "drop" for a in alerts)


def test_responsible_ai_review_holds_on_concentration():
    from ai_log_assistant import responsible_ai_review
    concentrated = responsible_ai_review({"US": 90, "IN": 10}, 100)
    assert not concentrated["safe_to_automate"]
    distributed = responsible_ai_review({"US": 30, "IN": 30, "BR": 40}, 100)
    assert distributed["safe_to_automate"]
