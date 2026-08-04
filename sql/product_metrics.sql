-- Product-analytics metric definitions (DuckDB / Presto-compatible).
-- The canonical, documented metric SQL a Product Analytics DE owns.

-- 1. DAU / MAU / stickiness by day
--    DAU = distinct users active that day; MAU = distinct users in trailing 30d.
CREATE OR REPLACE VIEW analytics.m_dau AS
SELECT d.full_date, COUNT(DISTINCT f.user_key) AS dau
FROM analytics.fact_events f JOIN analytics.dim_date d USING (date_key)
GROUP BY d.full_date ORDER BY d.full_date;

-- 2. N-day retention: of users active on their signup day, what share return on day N
--    (cohort = signup date; measured against days-since-signup)
CREATE OR REPLACE VIEW analytics.m_retention AS
WITH activity AS (
  SELECT DISTINCT u.user_key, u.signup_date,
         DATE_DIFF('day', u.signup_date, f.event_ts::DATE) AS day_n
  FROM analytics.fact_events f JOIN analytics.dim_user u USING (user_key)
  WHERE f.event_ts::DATE >= u.signup_date
)
SELECT day_n,
       COUNT(DISTINCT user_key) AS retained_users
FROM activity WHERE day_n BETWEEN 0 AND 14
GROUP BY day_n ORDER BY day_n;

-- 3. Engagement funnel per session: impression -> engagement -> post_create
CREATE OR REPLACE VIEW analytics.m_funnel AS
SELECT
  COUNT(DISTINCT session_id)                                                          AS sessions,
  COUNT(DISTINCT CASE WHEN event_type='impression' THEN session_id END)              AS with_impression,
  COUNT(DISTINCT CASE WHEN event_type='engagement' THEN session_id END)              AS with_engagement,
  COUNT(DISTINCT CASE WHEN event_type='post_create' THEN session_id END)             AS with_post
FROM analytics.fact_events;

-- 4. Surface engagement mix (which surface drives active engagement)
CREATE OR REPLACE VIEW analytics.m_surface AS
SELECT surface,
       COUNT(*) FILTER (WHERE event_type='engagement') AS engagements,
       COUNT(*) AS events,
       ROUND(100.0 * COUNT(*) FILTER (WHERE event_type='engagement') / COUNT(*), 2) AS engagement_rate_pct
FROM analytics.fact_events
GROUP BY surface ORDER BY engagement_rate_pct DESC;
