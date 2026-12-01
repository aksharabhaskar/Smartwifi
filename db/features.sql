-- ============================================================
--  SMART-WiFi : the 8 load-bearing features, each as SQL
--  Every query runs against the schema built by the loader pipeline.
-- ============================================================


-- ------------------------------------------------------------
-- FEATURE 1 (student) : "Is it worth staying here for my task?"
--   The ONLY feature that uses task_profile weights.
--   Takes the latest client_measurement, scores it against every
--   task's weighting, and gives a per-task verdict.
--   Demonstrates: CROSS JOIN, arithmetic, MIN/MAX clamping, CASE.
-- ------------------------------------------------------------
WITH m AS (
    SELECT * FROM client_measurement ORDER BY measurement_id DESC LIMIT 1
),
scored AS (
    SELECT t.task_name,
           ROUND(
             MIN(MAX(m.speed_mbps/100.0,0),1)       * t.speed_weight
           + MIN(MAX(1-m.latency_ms/200.0,0),1)     * t.latency_weight
           + MIN(MAX(1-m.packet_loss_pct/5.0,0),1)  * t.packet_loss_weight
           + MIN(MAX(1-m.jitter_ms/50.0,0),1)       * t.jitter_weight
           + MIN(MAX((m.signal_dbm+100)/50.0,0),1)  * t.signal_weight
           , 1) AS score
    FROM m CROSS JOIN task_profile t
)
SELECT task_name, score,
       CASE WHEN score >= 70 THEN 'Good here'
            WHEN score >= 55 THEN 'Usable'
            ELSE 'Move elsewhere' END AS verdict
FROM scored
ORDER BY score DESC;


-- ------------------------------------------------------------
-- FEATURE 2 (student) : Live AP health -- "busier than usual?"
--   Compares an AP's latest client count to its own historical
--   average at the SAME hour of day.
--   Demonstrates: self-join on hour-of-day, aggregation, CASE.
-- ------------------------------------------------------------
WITH latest AS (
    SELECT ap_id, MAX(recorded_at) AS mx
    FROM ap_status_snapshot GROUP BY ap_id
),
cur AS (
    SELECT s.ap_id, s.clients AS cur_clients,
           CAST(strftime('%H', s.recorded_at) AS INT) AS hr
    FROM ap_status_snapshot s
    JOIN latest l ON l.ap_id = s.ap_id AND l.mx = s.recorded_at
)
SELECT ap.ap_name,
       cur.cur_clients,
       ROUND(AVG(h.clients),1) AS usual_this_hour,
       CASE WHEN cur.cur_clients > AVG(h.clients)*1.25 THEN 'Busier than usual'
            WHEN cur.cur_clients < AVG(h.clients)*0.75 THEN 'Quieter than usual'
            ELSE 'About normal' END AS status
FROM cur
JOIN access_point ap ON ap.ap_id = cur.ap_id
JOIN ap_status_snapshot h
     ON h.ap_id = cur.ap_id
    AND CAST(strftime('%H', h.recorded_at) AS INT) = cur.hr
GROUP BY cur.ap_id
ORDER BY ap.ap_name
LIMIT 8;


-- ------------------------------------------------------------
-- FEATURE 3 (admin) : Congestion history  (reads the incidents table)
--   Incidents per AP with severity breakdown.
--   Demonstrates: GROUP BY, conditional SUM, the derived incident table.
-- ------------------------------------------------------------
SELECT ap_name,
       COUNT(*)                              AS incidents,
       SUM(CASE WHEN severity='Critical' THEN 1 ELSE 0 END) AS critical,
       SUM(CASE WHEN severity='High'     THEN 1 ELSE 0 END) AS high,
       MAX(peak_value)                       AS worst_peak_clients
FROM congestion_incident
WHERE source_type = 'snapshot'
GROUP BY ap_name
ORDER BY incidents DESC
LIMIT 10;


-- ------------------------------------------------------------
-- FEATURE 4 (admin) : Capacity planning
--   Average / peak load vs rated capacity -> recommendation.
--   Demonstrates: JOIN to threshold_profile, ratio math, CASE.
-- ------------------------------------------------------------
SELECT ap.ap_name, l.location_name,
       ROUND(AVG(s.clients),1)                                AS avg_clients,
       MAX(s.clients)                                         AS peak_clients,
       tp.max_connected_users                                 AS capacity,
       ROUND(100.0*AVG(s.clients)/tp.max_connected_users,0)   AS avg_pct_of_cap,
       CASE WHEN MAX(s.clients) > tp.max_connected_users      THEN 'Over capacity - consider another AP'
            WHEN AVG(s.clients) > 0.70*tp.max_connected_users THEN 'Runs hot - monitor'
            ELSE 'Within capacity' END                        AS recommendation
FROM ap_status_snapshot s
JOIN access_point ap ON ap.ap_id = s.ap_id
JOIN location l      ON l.location_id = ap.location_id
CROSS JOIN (SELECT max_connected_users FROM threshold_profile LIMIT 1) tp
WHERE s.status_id = 1
GROUP BY ap.ap_id
ORDER BY avg_pct_of_cap DESC
LIMIT 10;


-- ------------------------------------------------------------
-- FEATURE 5 (admin) : Threshold management  (a VIEW, live-recomputing)
--   Classification derived from the CURRENT threshold at query time,
--   so changing the threshold instantly changes every result.
--   Demonstrates: CREATE VIEW, CASE rule, config-driven logic.
-- ------------------------------------------------------------
DROP VIEW IF EXISTS v_live_congestion;
CREATE VIEW v_live_congestion AS
SELECT s.snapshot_id, s.ap_id, s.recorded_at, s.clients,
       tp.max_connected_users AS cap,
       CASE WHEN s.status_id = 0                               THEN 'Offline'
            WHEN s.clients >= 0.90*tp.max_connected_users      THEN 'Critical'
            WHEN s.clients >= 0.70*tp.max_connected_users      THEN 'High'
            WHEN s.clients >= 0.40*tp.max_connected_users      THEN 'Medium'
            ELSE 'Low' END                                     AS derived_level,
       CASE WHEN s.status_id = 1
             AND s.clients >= 0.70*tp.max_connected_users THEN 1 ELSE 0 END AS derived_flag
FROM ap_status_snapshot s
CROSS JOIN (SELECT max_connected_users FROM threshold_profile LIMIT 1) tp;

-- how many congested right now under the current threshold:
SELECT max_connected_users AS current_capacity FROM threshold_profile LIMIT 1;
SELECT COUNT(*) AS congested_under_current_threshold FROM v_live_congestion WHERE derived_flag = 1;


-- ------------------------------------------------------------
-- FEATURE 6 (admin) : What-if capacity planner for an event
--   Given a location, an hour, and expected attendance, compare to
--   historical load at that hour and the rated capacity.
--   (Parameters shown as literals: 'SEMINARHALL', hour 14, 80 people.)
--   Demonstrates: filtered aggregation, parameter-driven risk logic.
-- ------------------------------------------------------------
SELECT l.location_name,
       14                                                   AS planned_hour,
       80                                                   AS expected_attendance,
       ROUND(AVG(s.clients),1)                              AS usual_load_at_hour,
       tp.max_connected_users                               AS capacity,
       CASE WHEN 80 > tp.max_connected_users                THEN 'High risk - over capacity'
            WHEN 80 > 0.70*tp.max_connected_users           THEN 'Medium risk'
            ELSE 'Low risk' END                             AS risk
FROM ap_status_snapshot s
JOIN access_point ap ON ap.ap_id = s.ap_id
JOIN location l      ON l.location_id = ap.location_id
CROSS JOIN (SELECT max_connected_users FROM threshold_profile LIMIT 1) tp
WHERE l.location_name = 'SEMINARHALL'
  AND CAST(strftime('%H', s.recorded_at) AS INT) = 14
GROUP BY ap.ap_id;


-- ------------------------------------------------------------
-- FEATURE 7 (admin) : Most overloaded APs
--   Ranking by how often each AP was congested.
--   Demonstrates: GROUP BY, % of time, ORDER BY ranking.
-- ------------------------------------------------------------
SELECT ap.ap_name, l.location_name, l.floor,
       SUM(s.congestion_flag)                               AS congested_samples,
       ROUND(100.0*SUM(s.congestion_flag)/COUNT(*),1)       AS pct_time_congested,
       MAX(s.clients)                                       AS peak_clients
FROM ap_status_snapshot s
JOIN access_point ap ON ap.ap_id = s.ap_id
JOIN location l      ON l.location_id = ap.location_id
WHERE s.status_id = 1
GROUP BY ap.ap_id
ORDER BY congested_samples DESC
LIMIT 10;


-- ------------------------------------------------------------
-- FEATURE 8 (student) : Best location recommendation
--   Least-busy online spots right now (optionally same floor).
--   Floor-based for now; swap ORDER BY to distance once GPS exists.
--   Demonstrates: latest-row subquery, JOIN chain, ORDER BY load.
-- ------------------------------------------------------------
WITH latest AS (
    SELECT ap_id, MAX(recorded_at) AS mx
    FROM ap_status_snapshot GROUP BY ap_id
)
SELECT l.location_name, l.floor, s.clients AS current_clients, s.load_level
FROM ap_status_snapshot s
JOIN latest       ON latest.ap_id = s.ap_id AND latest.mx = s.recorded_at
JOIN access_point ap ON ap.ap_id = s.ap_id
JOIN location l      ON l.location_id = ap.location_id
WHERE s.status_id = 1
  AND l.floor = 'First Floor'          -- optional filter; remove for whole dept
ORDER BY s.clients ASC
LIMIT 5;
