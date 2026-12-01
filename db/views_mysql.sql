-- ============================================================
--  SMART-WiFi : MySQL views (relational / descriptive only)
--  Client-measurement views (v_client_eval, v_client_incidents,
--  v_worth_staying) are NOT here — that data lives in MongoDB and
--  is computed in Python (see app/backend/db.py).
--
--  Load:  Get-Content db/views_mysql.sql | docker exec -i smartwifi-mysql mysql -uroot -psmartwifi123 smartwifi
-- ============================================================
USE smartwifi;

DROP VIEW IF EXISTS v_admin_view;
DROP VIEW IF EXISTS v_student_view;
DROP VIEW IF EXISTS v_usually_congested;
DROP VIEW IF EXISTS v_ap_map;
DROP VIEW IF EXISTS v_usual_load_by_hour;

-- Usual load per location per hour (descriptive)
CREATE VIEW v_usual_load_by_hour AS
SELECT l.location_name,
       HOUR(s.recorded_at) AS hour,
       ROUND(AVG(s.clients),1) AS avg_clients,
       (SELECT max_connected_users FROM threshold_profile LIMIT 1) AS capacity
FROM ap_status_snapshot s
JOIN access_point ap ON ap.ap_id = s.ap_id
JOIN location l      ON l.location_id = ap.location_id
WHERE s.status_id = 1
GROUP BY l.location_name, HOUR(s.recorded_at);

-- AP map with descriptive avg load
CREATE VIEW v_ap_map AS
SELECT ap.ap_name, l.location_name, l.floor, l.latitude, l.longitude,
       ROUND(AVG(s.clients),1) AS avg_clients
FROM access_point ap
JOIN location l ON l.location_id = ap.location_id
LEFT JOIN ap_status_snapshot s ON s.ap_id = ap.ap_id AND s.status_id = 1
GROUP BY ap.ap_id, ap.ap_name, l.location_name, l.floor, l.latitude, l.longitude;

-- Usually-busy count per hour (kept for completeness; frontend uses consistently-busy)
CREATE VIEW v_usually_congested AS
SELECT hour, COUNT(*) AS locations_usually_busy
FROM v_usual_load_by_hour
WHERE avg_clients >= 0.7 * capacity
GROUP BY hour
ORDER BY hour;

-- STUDENT external view: typical state per location (averaged over the day, never empty)
CREATE VIEW v_student_view AS
SELECT l.location_name, l.floor,
       ROUND(AVG(s.clients),1) AS current_clients,
       CASE
         WHEN AVG(s.clients) >= 0.7*(SELECT max_connected_users FROM threshold_profile LIMIT 1) THEN 'High'
         WHEN AVG(s.clients) >= 0.4*(SELECT max_connected_users FROM threshold_profile LIMIT 1) THEN 'Medium'
         ELSE 'Low'
       END AS load_level,
       'Typical' AS busy_status
FROM ap_status_snapshot s
JOIN access_point ap ON ap.ap_id = s.ap_id
JOIN location l      ON l.location_id = ap.location_id
WHERE s.status_id = 1
GROUP BY l.location_name, l.floor;
