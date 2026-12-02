"""Smoke-test the running SMART-WiFi backend.

Usage:  python test_live.py http://localhost:5000
        python test_live.py https://smartwifi-153182819314.asia-south1.run.app

Exits 0 on all-PASS, 1 if any critical test fails.  DB-backed endpoints are
reported as SKIP when the backend can't reach MySQL (so the test run is
still useful when the DB is down)."""
import sys, json, time, uuid
from urllib import request, error, parse
from concurrent.futures import ThreadPoolExecutor

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:5000"

PASS = "PASS"
FAIL = "FAIL"
SKIP = "SKIP"

tally = {"PASS": 0, "FAIL": 0, "SKIP": 0}
critical_fail = False


def _call(method, path, body=None, timeout=15):
    url = BASE + path
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = request.Request(url, data=data, method=method, headers=headers)
    try:
        with request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, raw
    except error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return 0, str(e).encode()


def report(name, verdict, detail=""):
    tally[verdict] += 1
    if verdict == FAIL:
        global critical_fail
        critical_fail = True
    marker = {"PASS": "[PASS]", "FAIL": "[FAIL]", "SKIP": "[SKIP]"}[verdict]
    print(f"{marker} {name}  {detail}")


db_up = True  # set by the first DB-backed call; subsequent DB tests downgrade to SKIP


def expect(name, status, raw, want_status, want_substr=None, needs_db=False):
    body = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
    if needs_db and not db_up and status in (500, 502, 503):
        report(name, SKIP, "(DB unavailable)")
        return False
    if status != want_status:
        report(name, FAIL, f"(got status={status}, want={want_status}, body={body[:120]!r})")
        return False
    if want_substr is not None and want_substr not in body:
        report(name, FAIL, f"(body missing {want_substr!r}; got {body[:120]!r})")
        return False
    report(name, PASS, f"(status={status})")
    return True


def probe_db():
    """Any admin JSON endpoint touches MySQL. If /admin/kpis returns 5xx, assume DB is down."""
    global db_up
    status, _ = _call("GET", "/api/admin/kpis")
    db_up = (status == 200)
    print(f"# DB health probe: /api/admin/kpis -> {status}  (db_up={db_up})")


print(f"SMART-WiFi live tests against  {BASE}")
print("=" * 72)
t0 = time.time()
probe_db()

# 1. Ping endpoint — no DB
status, raw = _call("GET", "/api/ping")
expect("ping returns 204 No Content", status, raw, 204)

# 2. Speed-test blob — no DB
status, raw = _call("GET", "/api/speedtest-payload?bytes=100000")
expect("speedtest-payload serves bytes", status, raw, 200)

# 3. Bad input -> 400 (not 500) on /api/student/measurement
status, raw = _call("POST", "/api/student/measurement", body=None)
expect("POST /measurement with no body returns 400", status, raw, 400)

# 4. Bad JSON body shape -> 400
status, raw = _call("POST", "/api/student/measurement", body={"client_id": "t"})
expect("POST /measurement missing fields returns 400", status, raw, 400)

# 5. Non-numeric metric -> 400 (not 500). save_measurement hits MySQL for the
# threshold before evaluating metrics, so this is DB-dependent.
status, raw = _call("POST", "/api/student/measurement", body={
    "client_id": "tester", "location_name": "Lab 1", "task_type_id": 1,
    "speed_mbps": "abc", "latency_ms": 10, "jitter_ms": 2,
})
expect("POST /measurement with non-numeric metric returns 400", status, raw, 400, needs_db=True)

# 6. worth-staying with no id -> 400
status, raw = _call("GET", "/api/student/worth-staying")
expect("GET /worth-staying without id returns 400", status, raw, 400)

# 7. worth-staying with malformed id -> 200 empty list (was 500 before the fix)
status, raw = _call("GET", "/api/student/worth-staying?measurement_id=notanid")
expect("GET /worth-staying with bad id returns 200 []", status, raw, 200, want_substr="[]")

# 8. threshold validation -> 400 for out of range. PUT path writes to MySQL then
# re-reads the row, so the 400 happens before the DB call but the 200 response
# path needs the DB; mark as DB-dependent.
status, raw = _call("PUT", "/api/admin/threshold", body={"min_health_score": 1000})
expect("PUT /threshold out-of-range returns 400", status, raw, 400, needs_db=True)

# 9. threshold validation -> 400 for non-numeric
status, raw = _call("PUT", "/api/admin/threshold", body={"min_health_score": "abc"})
expect("PUT /threshold non-numeric returns 400", status, raw, 400, needs_db=True)

# 10. admin KPI route — DB-dependent
status, raw = _call("GET", "/api/admin/kpis")
expect("GET /admin/kpis returns 200 JSON", status, raw, 200, needs_db=True)

# 11. admin AP map — DB-dependent
status, raw = _call("GET", "/api/admin/ap-map")
expect("GET /admin/ap-map returns 200 JSON", status, raw, 200, needs_db=True)

# 12. events list — DB-dependent
status, raw = _call("GET", "/api/admin/events")
expect("GET /admin/events returns 200 JSON", status, raw, 200, needs_db=True)

# 13. event-types — DB-independent (static list)
status, raw = _call("GET", "/api/admin/event-types")
expect("GET /admin/event-types returns 200 JSON", status, raw, 200, want_substr="assessment")

# 14. Concurrent bookings of the same free room/slot: exactly one 201, one 409.
# Picks a real location from the live DB, uses a far-future slot to avoid any
# pre-existing bookings, and fires both POSTs in parallel. Verifies the loser
# gets a clean 409 (not a 500) and that the DB holds exactly one event row.
def _pick_free_location():
    status, raw = _call("GET", "/api/admin/ap-map")
    if status != 200:
        return None
    try:
        rows = json.loads(raw)
    except Exception:
        return None
    for r in rows:
        nm = r.get("location_name")
        if nm:
            return nm
    return None

def _count_events_named(loc, event_name):
    qs = parse.urlencode({"location_name": loc})
    status, raw = _call("GET", f"/api/admin/events?{qs}")
    if status != 200:
        return -1
    try:
        rows = json.loads(raw)
    except Exception:
        return -1
    return sum(1 for r in rows if r.get("event_name") == event_name)

if db_up:
    loc = _pick_free_location()
    if not loc:
        report("concurrent bookings of same room/slot", SKIP, "(no location in DB)")
    else:
        # Pick a unique far-future slot per run so a prior run's booking doesn't
        # pre-empt this one (the whole point is to race on a FREE room).
        u = uuid.uuid4().int
        year = 2090 + (u % 10)
        day  = 1 + ((u >> 4) % 28)
        hour = 9 + ((u >> 9) % 8)
        start_time = f"{year}-01-{day:02d} {hour:02d}:00:00"
        end_time   = f"{year}-01-{day:02d} {hour + 1:02d}:00:00"
        tag = f"concurrency-{uuid.uuid4().hex[:8]}"
        body = {"event_name": tag, "event_type": "assessment",
                "location_name": loc, "start_time": start_time,
                "end_time": end_time, "expected_attendance": 1}
        def _fire(_):
            return _call("POST", "/api/admin/event", body=body)
        with ThreadPoolExecutor(max_workers=2) as ex:
            results = list(ex.map(_fire, range(2)))
        statuses = sorted(s for s, _ in results)
        bodies = [r for _, r in results]
        if statuses == [201, 409]:
            # No 500, and the loser said "already booked" rather than crashing.
            msg_ok = any(b"already booked" in (b or b"") for b in bodies)
            n = _count_events_named(loc, tag)
            if n == 1 and msg_ok:
                report("concurrent bookings: one 201, one clean 409, one row", PASS,
                       f"(statuses={statuses}, rows={n})")
            else:
                report("concurrent bookings: one 201, one clean 409, one row", FAIL,
                       f"(statuses={statuses}, rows={n}, msg_ok={msg_ok})")
        else:
            report("concurrent bookings: one 201, one clean 409, one row", FAIL,
                   f"(statuses={statuses}, bodies={[b[:80] for b in bodies]!r})")
else:
    report("concurrent bookings of same room/slot", SKIP, "(DB unavailable)")

print("=" * 72)
elapsed = time.time() - t0
print(f"PASS={tally['PASS']}  FAIL={tally['FAIL']}  SKIP={tally['SKIP']}  ({elapsed:.1f}s)")
sys.exit(1 if critical_fail else 0)
