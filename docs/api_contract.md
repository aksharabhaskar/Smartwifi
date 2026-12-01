# SMART-WiFi — API Contract (CLIENT-MEASUREMENT DRIVEN)

Base URL (dev): `http://localhost:5000`
All responses: JSON. All reads come from the stored views in `db/views.sql`.

**MODEL**: Client measurements scored against threshold_profile are the ONLY live truth.
ap_status is DESCRIPTIVE context only (usual load by location/hour).

---

## Student endpoints

### 1. GET /api/student/overview
Usual state per location at the current hour (descriptive, not live congestion).
- Params: `floor` (optional; e.g. `First Floor`)
- Reads: `v_student_view`
- Returns: `[{location_name, floor, current_clients, load_level, busy_status}]`

### 2. GET /api/student/best-location
Locations ranked by usual load at current hour (quietest first).
- Params: `floor` (optional)
- Reads: `v_usual_load_by_hour` → `WHERE hour=CURRENT_HOUR [AND location IN (SELECT location WHERE floor=?)] ORDER BY avg_clients ASC`
- Returns: `[{location_name, avg_clients, capacity}]`

### 3. POST /api/student/measurement
Record a client-side measurement.
- Body (JSON): `{client_id, ap_name, location_name, task_type_id,
  speed_mbps, latency_ms, jitter_ms, packet_loss_pct, signal_dbm, signal_quality,
  client_latitude?, client_longitude?, gps_accuracy_m?}`
- Writes: `client_measurement`
- Returns: `{measurement_id}`

### 4. GET /api/student/worth-staying
Per-task verdict for a given measurement (F1).
- Params: `measurement_id` (required)
- Reads: `v_worth_staying` → `WHERE measurement_id=? ORDER BY score DESC`
- Returns: `[{task_name, score, verdict}]`

### 5. GET /api/student/busier-than-usual
Compare latest measurement location to its usual load at current hour.
- Params: `measurement_id` (required)
- Reads: `client_measurement` + `v_usual_load_by_hour`
- Backend logic: fetch measurement location, get usual_load for that location at current hour
- Returns: `{location_name, current_clients (from measurement context), usual_this_hour, status}`

### 6. GET /api/student/ap-map
AP locations with descriptive avg load (for map visualization).
- Params: none
- Reads: `v_ap_map`
- Returns: `[{ap_name, location_name, floor, latitude, longitude, avg_clients}]`

---

## Admin endpoints

### 7. GET /api/admin/ap-map
Same as student ap-map (admin sees full AP map).
- Params: none
- Reads: `v_ap_map`
- Returns: `[{ap_name, location_name, floor, latitude, longitude, avg_clients}]`

### 8. GET /api/admin/incidents
Client-reported incidents (the admin centerpiece).
- Params: `location_name` (optional), `severity` (optional: 'High' or 'Critical')
- Reads: `v_client_incidents` → `WHERE location_name=? AND/OR severity=? ORDER BY timestamp DESC`
- Returns: `[{measurement_id, location_name, ap_name, timestamp, latency_ms, packet_loss_pct, signal_dbm, breached, trigger_metric, severity}]`

### 9. GET /api/admin/usually-congested
Hours when locations are typically busy (descriptive).
- Params: none
- Reads: `v_usually_congested`
- Returns: `[{hour, locations_usually_busy}]`

### 10. GET /api/admin/whatif
Event risk planner: location at an hour vs usual load + capacity.
- Params: `location_name` (required), `hour` (required, 9–17), `expected` (required)
- Reads: `v_usual_load_by_hour` → `WHERE location_name=? AND hour=?`
- Backend computes:
  - `risk = 'High risk - over capacity'` if `expected > capacity`
  - `'Medium risk'` if `expected > 0.70*capacity`
  - else `'Low risk'`
- Returns: `{location_name, hour, expected, usual_load, capacity, risk}`

### 11. GET /api/admin/threshold
Read current threshold settings (shows live breach recount).
- Reads: `threshold_profile` + count of `v_client_incidents`
- Returns: `{max_latency_ms, max_packet_loss_pct, min_signal_dbm, breached_count}`

### 12. PUT /api/admin/threshold
Update threshold settings (live recount of client measurement breaches).
- Body: `{max_latency_ms?, max_packet_loss_pct?, min_signal_dbm?}` (all optional)
- Writes: `threshold_profile`
- Returns: `{max_latency_ms, max_packet_loss_pct, min_signal_dbm, breached_count}` (new count)

### 13. GET /api/admin/events
List scheduled events.
- Params: `location_name` (optional)
- Reads: `event` table joined with `location`
- Returns: `[{event_id, event_name, event_type, location_name, start_time, end_time, expected_attendance}]`

### 14. POST /api/admin/event
Create a new event.
- Body: `{event_name, event_type, location_name, start_time, end_time, expected_attendance}`
- Writes: `event`
- Returns: `{event_id}`

---

## REMOVED endpoints (from old ap_status-flag model)
- `/api/admin/most-overloaded` (relied on ap_status congestion_flag)
- `/api/admin/congestion-history` (relied on incidents from ap_status)
- `/api/admin/congestion-by-hour` (relied on ap_status congestion_flag)
- `/api/student/ap-health` (relied on "busier than usual" from ap_status snapshots)

## Notes for the backend
- Open the DB read-only for GETs where possible.
- All GETs are thin: run the view (± WHERE/ORDER BY/LIMIT), return rows as JSON.
- Only POST/PUT touch tables (`client_measurement`, `event`, `threshold_profile`).
- Never duplicate the scoring/threshold logic in Python — it lives in the views.
- CORS: enable for the frontend origin during dev.
