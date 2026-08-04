-- Product-analytics star schema (DuckDB local; Presto/Spark-SQL compatible shape).
-- Built from the VALIDATED event stream. fact_events at event grain, conformed
-- dimensions for user, date, event type, and surface/app.

CREATE SCHEMA IF NOT EXISTS analytics;

-- Date dimension
CREATE OR REPLACE TABLE analytics.dim_date AS
SELECT DISTINCT CAST(strftime(event_ts::TIMESTAMP, '%Y%m%d') AS INTEGER) AS date_key,
       event_ts::TIMESTAMP::DATE AS full_date,
       dayofweek(event_ts::TIMESTAMP) AS dow,
       CASE WHEN dayofweek(event_ts::TIMESTAMP) IN (0, 6) THEN TRUE ELSE FALSE END AS is_weekend
FROM validated_events;

-- User dimension (PII masked at model time — raw user_id never exposed downstream)
CREATE OR REPLACE TABLE analytics.dim_user AS
SELECT u.user_id,
       md5(u.user_id) AS user_key,          -- pseudonymized surrogate
       u.signup_date, u.home_app, u.country, u.device
FROM users u;

-- Event-type dimension
CREATE OR REPLACE TABLE analytics.dim_event_type AS
SELECT DISTINCT event_type,
       CASE event_type
         WHEN 'engagement' THEN 'active'
         WHEN 'post_create' THEN 'creator'
         ELSE 'passive' END AS engagement_class
FROM validated_events;

-- Fact table at event grain
CREATE OR REPLACE TABLE analytics.fact_events AS
SELECT e.event_id,
       md5(e.user_id) AS user_key,
       CAST(strftime(e.event_ts::TIMESTAMP, '%Y%m%d') AS INTEGER) AS date_key,
       e.event_type, e.session_id, e.app, e.surface, e.country,
       e.event_ts::TIMESTAMP AS event_ts
FROM validated_events e;

CREATE INDEX IF NOT EXISTS idx_fact_date ON analytics.fact_events(date_key);
CREATE INDEX IF NOT EXISTS idx_fact_user ON analytics.fact_events(user_key);
