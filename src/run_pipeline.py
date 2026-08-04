"""End-to-end: raw events -> logging validation -> star schema -> product metrics
-> SLA/DQ/privacy governance -> AI log-assistant. Writes reports/."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import duckdb

import ai_log_assistant as ai
import generate_events
import governance
from event_schema import validate_stream

DB = "data/warehouse.duckdb"


def main() -> dict:
    Path("data").mkdir(exist_ok=True)
    print("=== 1/6 Generating raw event stream ===")
    generate_events.generate()
    raw = json.loads(Path("data/raw_events.json").read_text())

    print("=== 2/6 Logging framework: validating events against schema registry ===")
    vs = validate_stream(raw)
    print(f"   logging quality {vs['logging_quality_pct']}% "
          f"({vs['invalid']:,} invalid); top reasons: {list(vs['reason_counts'].items())[:3]}")

    print("=== 3/6 Building star schema (DuckDB) from validated events ===")
    if Path(DB).exists():
        Path(DB).unlink()
    con = duckdb.connect(DB)
    con.register("validated_events", _to_relation(con, vs["_valid_events"]))
    con.execute("CREATE TABLE validated_events AS SELECT * FROM validated_events")
    con.execute("CREATE TABLE users AS SELECT * FROM read_csv_auto('data/users.csv', header=true)")
    con.execute(Path("sql/star_schema.sql").read_text())
    con.execute(Path("sql/product_metrics.sql").read_text())
    fact_rows = con.execute("SELECT COUNT(*) FROM analytics.fact_events").fetchone()[0]
    print(f"   fact_events rows: {fact_rows:,}")

    print("=== 4/6 Product analytics metrics ===")
    dau = con.execute("SELECT ROUND(AVG(dau),0) FROM analytics.m_dau").fetchone()[0]
    mau = con.execute("SELECT COUNT(DISTINCT user_key) FROM analytics.fact_events").fetchone()[0]
    funnel = con.execute("SELECT * FROM analytics.m_funnel").fetchdf().to_dict("records")[0]
    retention = con.execute("SELECT * FROM analytics.m_retention").fetchdf()
    d0 = int(retention[retention.day_n == 0]["retained_users"].iloc[0])
    d7 = int(retention[retention.day_n == 7]["retained_users"].iloc[0]) if 7 in retention.day_n.values else 0
    stickiness = round(dau / mau, 3)
    print(f"   avg DAU {dau:,.0f}, MAU {mau:,}, stickiness {stickiness}, "
          f"D7/D0 retention {round(100*d7/d0,1)}%")

    print("=== 5/6 Governance: SLA + data quality + privacy ===")
    dq = governance.data_quality_checks(vs)
    sla = governance.evaluate_slas(fact_rows, mau, dq["invalid_pct"])
    fact_df = con.execute("SELECT * FROM analytics.fact_events").fetchdf()
    priv = governance.privacy_review(fact_df)
    print(f"   DQ invalid {dq['invalid_pct']}% ({dq['status']}); "
          f"SLAs met: {sla['all_met']}; PII leak: {priv['pii_leak']}")

    print("=== 6/6 AI log-assistant (schema inference + drift + responsible-AI review) ===")
    proposed = ai.infer_schema([e for e in vs["_valid_events"] if e.get("event_type") == "engagement"][:500])
    daily = defaultdict(lambda: defaultdict(int))
    for e in vs["_valid_events"]:
        daily[e["event_type"]][e["event_ts"][:10]] += 1
    counts = {et: [daily[et][d] for d in sorted(daily[et])] for et in daily}
    drift = ai.detect_volume_drift(counts)
    # responsible-AI review of the invalid-event concentration by country
    inv_by_country = defaultdict(int)
    for e in raw:
        ok, _ = __import__("event_schema").validate_event(e)
        if not ok:
            inv_by_country[e.get("country", "unknown")] += 1
    rai = ai.responsible_ai_review(dict(inv_by_country), sum(inv_by_country.values()))
    print(f"   inferred {len(proposed)} fields for 'engagement'; "
          f"{drift['n_alerts']} volume-drift alerts; "
          f"auto-remediate safe: {rai['safe_to_automate']} ({rai['reason']})")

    result = {
        "logging_validation": {k: v for k, v in vs.items() if k != "_valid_events"},
        "warehouse": {"fact_rows": fact_rows},
        "product_metrics": {"avg_dau": dau, "mau": mau, "stickiness": stickiness,
                            "d7_over_d0_retention_pct": round(100 * d7 / d0, 1),
                            "funnel": funnel},
        "governance": {"data_quality": dq, "slas": sla, "privacy": priv},
        "ai_assistant": {"inferred_schema_engagement": proposed,
                         "volume_drift": drift, "responsible_ai_review": rai},
    }
    con.close()
    Path("reports").mkdir(exist_ok=True)
    Path("reports/platform_report.json").write_text(json.dumps(result, indent=2, default=str))
    print("\nResults written to reports/platform_report.json")
    return result


def _to_relation(con, events: list[dict]):
    import pandas as pd
    cols = ["event_id", "event_type", "user_id", "session_id", "event_ts", "surface", "app", "country"]
    return pd.DataFrame([{c: e.get(c) for c in cols} for e in events])


if __name__ == "__main__":
    main()
