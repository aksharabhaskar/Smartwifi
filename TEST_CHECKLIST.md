# SMART-WiFi — Pre-Demo Test Checklist

## What I already verified (sandbox, no DB needed)
- Health scoring: good > bad, bounded 0–100; Decimal thresholds don't crash.
- `evaluate` breach + severity grading correct; guarded against an empty `threshold_profile`.
- `_metrics_of` reads nested (backend) and flat (seed) docs; haversine distances sane.
- Task-fit weighting ranks suitable rooms high; `allocate_event` never exceeds a room's capacity.
- `nearby_aps`, `list_incidents`, `allocate_event` run without errors on mock data and return the fields the UI expects (incl. `capacity`).
- No dead JS references; HTML tags balanced; both Python files parse.

The checks below need your live MySQL + Mongo + Flask.

---

## 0. Pre-flight
- [ ] `docker ps` shows `smartwifi-mysql` and `smartwifi-mongo` both Up.
- [ ] Replaced `db.py`, `app.py` (backend) and `smartwifi_teal.html` (frontend) with the latest.
- [ ] Ran `create_student_table.sql` and `fix_coords.sql`.
- [ ] `cd app\backend; python app.py` starts with no traceback. Open http://localhost:5000.

## 1. Backend endpoints (run in PowerShell)
```powershell
curl.exe http://localhost:5000/api/admin/incidents
```
- [ ] Returns 4 incidents (CAD Lab 2, Room IS301 = Critical; Lab 2, Lab ASL011 = High), each with `health_score`.
```powershell
curl.exe "http://localhost:5000/api/student/nearby-aps?location_name=Lab%201"
```
- [ ] `origin` = Lab 1; nearest room is Lab 2 (~8m); one room has `recommended:true`.
```powershell
curl.exe "http://localhost:5000/api/admin/distribute?hour=14&total=120&task_type_id=1"
```
- [ ] Returns `rooms` with `assign`, `fit`, `source`, `capacity`, `status`; `task_name` set; no room's `resulting` exceeds its `capacity`.
```powershell
curl.exe http://localhost:5000/api/ping -I
```
- [ ] 204 No Content.

## 2. Student flow (browser)
- [ ] Student tab loads; task chips appear; location dropdown is themed (dark options, teal arrow — NOT grey/white).
- [ ] Pick a location → "Check my spot" → Speed/Latency/Jitter/Health fill in; verdict list appears.
- [ ] Proximity map draws: your room centered, nearby rooms placed by distance, numbers = health (live) or usual-load; ★ on the recommended room; NO "~" anywhere.
- [ ] Throttle DevTools → 3G → Check again → Health drops below 40.
- [ ] Scrollable lists (usual load near you) have thin teal scrollbars, no grey overlap.

## 3. Admin flow (browser)
- [ ] Scheduled events list appears near the TOP (under the stat cards), not only at the bottom.
- [ ] Stat cards populate (access points, incidents count, busiest, events).
- [ ] Incidents table shows Health / Weakest / Speed / Latency / Jitter / Severity.
- [ ] No "Threshold settings" panel (removed).
- [ ] Event planner has an "Event needs" dropdown. Change it between a demanding task (Video Call) and a light one → the split and Fit column shift. Rooms on fallback show `~load` next to their fit.

## 4. Recent updates — targeted
- [ ] After checking a spot, `SELECT * FROM student;` shows exactly ONE row (your browser id). Check again → still one row (PK blocks duplicates).
```powershell
docker exec -it smartwifi-mongo mongosh --quiet --eval "printjson(db.getSiblingDB('smartwifi').client_measurement.find().sort({timestamp:-1}).limit(1).toArray())"
```
- [ ] Newest measurement doc has a `student_id` field.
- [ ] Threshold is effectively 40: the 4 seed incidents are exactly the measurements with health < 40.

## 5. Edge cases
- [ ] Pick a location with no live reports nearby → map still renders, rooms show usual-load fallback (no crash, no "~").
- [ ] Planner with a huge attendee count (e.g. 9999) → banner says "Over capacity by N", table still fills rooms to their caps (none over).
- [ ] Switch Admin ↔ Student repeatedly → particle canvases keep rendering, no console errors.

## 6. Known non-issues (don't be alarmed)
- `app.py` still has a `/api/admin/threshold` endpoint; the UI no longer uses it. Harmless.
- Most rooms show task-fit via `~load` fallback until you collect more live measurements — expected, by design.
- Distances are small (2–16 m) because the campus coordinates are tightly clustered — correct.

## If anything fails
Copy the Flask traceback (from the terminal running `python app.py`) or the browser console (F12 → Console) and send it — that pinpoints the break.
