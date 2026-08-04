# Product Analytics Event Platform

**A data-engineering platform for a family-of-apps event stream: a schema-validated event logging framework, a scalable star-schema warehouse built from validated events, product-analytics metrics (DAU/MAU, retention, funnels), dataset SLAs + data-quality + privacy governance, and an AI-assisted logging workflow with a responsible-AI review. Python + SQL.**

> **In one breath:** Built an end-to-end Product Analytics data platform that ingests a 568k-event family-of-apps stream through a schema-validated logging framework (catching malformed events at ingest), models it into a scalable star-schema warehouse, computes the core product metrics (DAU/MAU, stickiness, N-day retention, engagement funnels), enforces dataset SLAs with data-quality and privacy governance (PII pseudonymization, k-anonymity), and adds an AI-assisted logging workflow — auto schema inference plus data-drift detection with a responsible-AI bias review before any automated remediation.

## The platform, end to end

```
 raw client events ─► logging framework ─► star schema ─► product metrics ─► governance ─► AI log-assistant
   (568k events,       (schema registry     (DuckDB:        (DAU/MAU,          (SLAs, DQ,     (schema inference,
    with defects)       + validator)         fact + dims)    retention,         privacy)       drift detection,
                                                             funnels)                          responsible-AI review)
```

Runs locally on **DuckDB** (Presto/Spark-SQL-compatible schema); at Meta scale the same models target the warehouse/lakehouse.

## Run it

```bash
pip install -r requirements.txt
python src/run_pipeline.py       # events -> validate -> star schema -> metrics -> governance -> AI
python src/build_dashboard.py    # product-analytics dashboard -> reports/dashboard.html
python -m pytest tests/ -q       # 12 tests
```

Sample run: **568,696 events**, logging quality **97.5%** (defects caught: invalid enums, missing required fields, wrong types, unknown event types), **554k** fact rows, avg **DAU 1,081 / MAU 5,448**, stickiness **0.198**, **D7/D0 retention 70%**, and the AI drift detector catches an injected day-18 logging regression (impression volume drop, robust-z −5.4).

## The five capabilities

### 1. Event logging framework ([src/event_schema.py](src/event_schema.py))
A schema registry (per event type, versioned) plus a validator that checks every event's fields, types, enums, and required-ness before it enters the warehouse — the "design logging solutions / improve the efficacy of logging data / triage issues" responsibility as code. Malformed events are quarantined with machine-readable reasons.

### 2. Scalable star-schema warehouse ([sql/star_schema.sql](sql/star_schema.sql))
`fact_events` at event grain with conformed `dim_user` (PII pseudonymized), `dim_date`, and `dim_event_type` — built only from validated events, indexed for the metric queries.

### 3. Product-analytics metrics ([sql/product_metrics.sql](sql/product_metrics.sql))
Canonical, documented SQL for DAU/MAU, stickiness, N-day cohort retention, the session engagement funnel, and surface engagement mix — the metrics a Product Analytics DE owns and defends.

### 4. Governance: SLAs + data quality + privacy ([src/governance.py](src/governance.py))
Per-dataset **SLAs** (freshness, completeness, validity) with breach detection; a **privacy model** that pseudonymizes `user_id`, confirms no raw PII reaches the fact table, and enforces a **k-anonymity** floor on reportable segments; and DQ status rolled up from the logging validator.

### 5. AI-assisted logging workflow + responsible AI ([src/ai_log_assistant.py](src/ai_log_assistant.py))
- **Schema inference** auto-proposes an event schema from sample logs (accelerates onboarding a new event type).
- **Volume-drift detection** (local-baseline robust z-score, trend-aware) surfaces logging regressions on any partition.
- **Responsible-AI review** gates auto-remediation: if a drift alert's events concentrate in one country/segment (>70%), it holds for human review instead of acting — a bias/quality check on the AI's own output, mapping to the "responsible, ethical AI practices" preferred qualification.

## Design choices worth noting

- **Logging quality is caught at ingest, not discovered in a dashboard.** The validator quarantines malformed events with reasons before they can corrupt metrics.
- **Metrics bind only to validated, modeled data** — the whole point of the layered platform.
- **Privacy by construction.** `user_id` is pseudonymized in the model; a test fails the build if any raw PII column reaches the fact table.
- **The AI workflow is trend-aware and governed.** Drift detection uses a local baseline so it doesn't false-alarm on organic growth, and every automated action passes a responsible-AI concentration check first.
- **Graded against injected truth.** The generator seeds a day-18 logging regression and specific defect types; tests assert the framework and drift detector catch them.

## Data & compliance

All users, events, and metrics are synthetic and seeded. No real user, event, or platform data is used or represented.

---

*Francis Oluwatobi · oluwatobi.ou@gmail.com*
