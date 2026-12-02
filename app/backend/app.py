"""
SMART-WiFi backend — dual database.
  MySQL (via db.sql/db.execute)   : all relational tables + views
  MongoDB (via db.* functions)    : client_measurement + the breach pipeline

Run:  python app.py      (from app/backend/)
Prereqs: pip install flask flask-cors pymysql pymongo ; MySQL+Mongo containers up.
"""
import os
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from pathlib import Path
import db   # same folder

app = Flask(__name__)
CORS(app)

FRONTEND_PATH = Path(__file__).parent.parent / "frontend"


def current_hour():
    """Hour of day clamped to the data's window (9..17) so panels never come back empty."""
    import datetime as _dt
    return max(9, min(17, _dt.datetime.now().hour))


# ---------- serve the frontend ----------
@app.route('/')
def index():
    return send_from_directory(str(FRONTEND_PATH), 'smartwifi_landing.html')

@app.route('/app')
def app_page():
    return send_from_directory(str(FRONTEND_PATH), 'smartwifi_teal.html')

@app.route('/<path:path>')
def serve_frontend(path):
    return send_from_directory(str(FRONTEND_PATH), path)


# ============================================================
# STUDENT
# ============================================================
@app.route('/api/student/overview')
def student_overview():
    floor = request.args.get('floor')
    if floor:
        return jsonify(db.sql("SELECT * FROM v_student_view WHERE floor=%s", (floor,)))
    return jsonify(db.sql("SELECT * FROM v_student_view"))


@app.route('/api/student/best-location')
def best_location():
    floor = request.args.get('floor')
    hr = current_hour()
    if floor:
        rows = db.sql("""SELECT u.location_name, u.avg_clients, u.capacity, m.floor
                         FROM v_usual_load_by_hour u
                         JOIN (SELECT location_name, floor FROM v_ap_map GROUP BY location_name, floor) m
                           ON m.location_name = u.location_name
                         WHERE u.hour=%s AND m.floor=%s
                         ORDER BY u.avg_clients ASC""", (hr, floor))
    else:
        rows = db.sql("""SELECT location_name, avg_clients, capacity
                         FROM v_usual_load_by_hour WHERE hour=%s
                         ORDER BY avg_clients ASC""", (hr,))
    return jsonify(rows)


@app.route('/api/ping')
def ping():
    """Tiny endpoint the browser times to measure latency + jitter."""
    return ('', 204)


@app.route('/api/speedtest-payload')
def speedtest_payload():
    """Fixed-size blob the browser downloads to estimate throughput."""
    from flask import Response
    size = request.args.get('bytes', default=2_000_000, type=int)
    size = max(100_000, min(size, 10_000_000))   # clamp 0.1–10 MB
    return Response(b'\0' * size, mimetype='application/octet-stream',
                    headers={'Cache-Control': 'no-store'})


@app.route('/api/student/measurement', methods=['POST'])
def create_measurement():
    data = request.get_json(silent=True) or {}
    required = ['client_id', 'location_name', 'task_type_id',
                'speed_mbps', 'latency_ms', 'jitter_ms']
    for f in required:
        if f not in data:
            return jsonify({"error": f"Missing required field: {f}"}), 400
    try:
        mid, breached = db.save_measurement(data)   # Mongo insert + MySQL incident on breach
    except (TypeError, ValueError) as e:
        return jsonify({"error": f"Invalid metric value: {e}"}), 400
    return jsonify({"measurement_id": mid, "breached": breached}), 201


@app.route('/api/student/worth-staying')
def worth_staying():
    mid = request.args.get('measurement_id')
    if not mid:
        return jsonify({"error": "measurement_id is required"}), 400
    return jsonify(db.worth_staying(mid))


@app.route('/api/student/busier-than-usual')
def busier_than_usual():
    mid = request.args.get('measurement_id')
    if not mid:
        return jsonify({"error": "measurement_id is required"}), 400
    doc = db.get_measurement(mid)
    if not doc:
        return jsonify({"error": "Measurement not found"}), 404
    location_name = doc.get('location_name')
    ap_name = doc.get('ap_name')
    hr = current_hour()
    usual = db.sql("""SELECT avg_clients FROM v_usual_load_by_hour
                      WHERE location_name=%s AND hour=%s""", (location_name, hr), one=True)
    usual_this_hour = float(usual['avg_clients']) if usual else 0
    cur = db.sql("""SELECT clients FROM ap_status_snapshot
                    WHERE ap_id=(SELECT ap_id FROM access_point WHERE ap_name=%s)
                    ORDER BY recorded_at DESC LIMIT 1""", (ap_name,), one=True)
    current_clients = float(cur['clients']) if cur else 0
    if current_clients > usual_this_hour * 1.25:
        status = 'Busier than usual'
    elif current_clients < usual_this_hour * 0.75:
        status = 'Quieter than usual'
    else:
        status = 'About normal'
    return jsonify({"location_name": location_name, "current_clients": current_clients,
                    "usual_this_hour": usual_this_hour, "status": status})


@app.route('/api/student/ap-map')
def student_ap_map():
    return jsonify(db.ap_map_with_network())


@app.route('/api/student/nearby-aps')
def student_nearby_aps():
    """Nearest rooms to the student's picked location, ranked by distance and
    tagged with live-report health or historical usual-load as fallback."""
    loc = request.args.get('location_name')
    if not loc:
        return jsonify({"error": "location_name is required"}), 400
    limit = request.args.get('limit', default=6, type=int)
    return jsonify(db.nearby_aps(loc, limit))


@app.route('/api/student/tasks')
def student_tasks():
    return jsonify(db.sql("""SELECT task_type_id, task_name, speed_weight, latency_weight,
                                    packet_loss_weight, jitter_weight, signal_weight
                             FROM task_profile ORDER BY task_type_id"""))


# ============================================================
# ADMIN
# ============================================================
@app.route('/api/admin/ap-map')
def admin_ap_map():
    """AP map enriched with a 0..100 network score, whole-number usual-client
    counts, %-of-capacity and a consistently-busy flag. Backs both the topology
    map and the Busiest-APs table."""
    return jsonify(db.ap_map_with_network())


@app.route('/api/admin/kpis')
def admin_kpis():
    """Four KPI tiles: clients online, APs healthy/total, open incidents, avg health."""
    return jsonify(db.admin_kpis())


@app.route('/api/admin/timeseries')
def admin_timeseries():
    """Real clients-over-time series (+ fleet capacity and a health series) behind
    the gradient chart and its two companion small-multiples."""
    return jsonify(db.clients_timeseries())


@app.route('/api/admin/incidents')
def admin_incidents():
    """Client-reported incidents, live from MongoDB."""
    loc = request.args.get('location_name')
    sev = request.args.get('severity')
    rows = db.list_incidents()
    if loc:
        rows = [r for r in rows if r['location_name'] == loc]
    if sev:
        rows = [r for r in rows if r['severity'] == sev]
    return jsonify(rows)


@app.route('/api/admin/consistently-busy')
def consistently_busy():
    return jsonify(db.sql("""
        SELECT l.location_name, ROUND(AVG(s.clients)) AS avg_clients
        FROM ap_status_snapshot s
        JOIN access_point ap ON ap.ap_id = s.ap_id
        JOIN location l      ON l.location_id = ap.location_id
        WHERE s.status_id = 1
        GROUP BY l.location_name
        HAVING AVG(s.clients) >= 0.7 * (SELECT max_connected_users FROM threshold_profile LIMIT 1)
        ORDER BY avg_clients DESC"""))


@app.route('/api/admin/whatif')
def whatif():
    loc = request.args.get('location_name')
    hour = request.args.get('hour', type=int)
    expected = request.args.get('expected', type=int)
    if not (loc and hour is not None and expected is not None):
        return jsonify({"error": "location_name, hour, expected required"}), 400
    row = db.sql("SELECT avg_clients, capacity FROM v_usual_load_by_hour WHERE location_name=%s AND hour=%s",
                 (loc, hour), one=True)
    if not row:
        return jsonify({"error": "No data for that location/hour"}), 404
    cap, usual = row['capacity'], row['avg_clients']
    risk = 'High risk - over capacity' if expected > cap else 'Medium risk' if expected > 0.7*cap else 'Low risk'
    return jsonify({"location_name": loc, "hour": hour, "expected": expected,
                    "usual_load": usual, "capacity": cap, "risk": risk})


@app.route('/api/admin/event-types')
def admin_event_types():
    return jsonify(db.EVENT_TYPES)


def _slot(date, sh, eh):
    import datetime as _dt
    date = date or _dt.date.today().isoformat()
    return f"{date} {int(sh):02d}:00:00", f"{date} {int(eh):02d}:00:00", max(9, min(17, int(sh)))


@app.route('/api/admin/allocate')
def admin_allocate():
    """Preview how an event's attendees would be spread across free rooms."""
    key = request.args.get('event', default='assessment')
    attendees = request.args.get('attendees', type=int, default=0)
    sh = request.args.get('start', type=int, default=14)
    eh = request.args.get('end', type=int, default=sh + 1)
    if eh <= sh:
        return jsonify({"error": "End time must be after start time."}), 400
    start_dt, end_dt, hour = _slot(request.args.get('date'), sh, eh)
    return jsonify(db.allocate_event(key, attendees, hour, start_dt, end_dt))


@app.route('/api/admin/schedule-event', methods=['POST'])
def schedule_event():
    """Book an event: re-run the allocation against current bookings and insert one
    event row per assigned room. Rejects rooms that got taken in the meantime."""
    d = request.get_json(silent=True) or {}
    for f in ('event', 'attendees', 'date', 'start', 'end'):
        if f not in d:
            return jsonify({"error": f"Missing field: {f}"}), 400
    try:
        sh, eh, attendees = int(d['start']), int(d['end']), int(d['attendees'])
    except (TypeError, ValueError):
        return jsonify({"error": "start, end and attendees must be integers."}), 400
    if eh <= sh:
        return jsonify({"error": "End time must be after start time."}), 400
    start_dt, end_dt, hour = _slot(d['date'], sh, eh)
    plan = db.allocate_event(d['event'], attendees, hour, start_dt, end_dt)
    if not plan['rooms']:
        return jsonify({"error": "No free rooms for that slot.", **plan}), 409
    # Atomic booking: a concurrent admin cannot slip a conflicting event in
    # between the allocation and the inserts; the transaction holds a row
    # lock on overlapping events and rolls back if any room was taken.
    conflicts = db.book_event_rooms(plan['event'], d['event'], start_dt, end_dt, plan['rooms'])
    if conflicts:
        return jsonify({"error": "Some rooms were taken while booking.",
                        "conflicts": conflicts, **plan}), 409
    return jsonify({"scheduled": True, **plan}), 201


@app.route('/api/admin/threshold', methods=['GET', 'PUT'])
def threshold():
    if request.method == 'GET':
        t = db.get_threshold()
        if not t:
            return jsonify({"error": "No threshold profile"}), 404
        return jsonify({"min_health_score": t.get('min_health_score', 40),
                        "breached_count": db.count_breached()})
    data = request.get_json(silent=True) or {}
    if 'min_health_score' not in data:
        return jsonify({"error": "No threshold fields provided"}), 400
    try:
        mhs = int(data['min_health_score'])
    except (TypeError, ValueError):
        return jsonify({"error": "min_health_score must be an integer"}), 400
    if not 0 <= mhs <= 100:
        return jsonify({"error": "min_health_score must be between 0 and 100"}), 400
    db.execute("UPDATE threshold_profile SET min_health_score=%s", (mhs,))
    t = db.get_threshold()
    return jsonify({"min_health_score": t.get('min_health_score', 40),
                    "breached_count": db.count_breached()})


@app.route('/api/admin/events')
def get_events():
    loc = request.args.get('location_name')
    base = """SELECT e.event_id, e.event_name, e.event_type, l.location_name,
                     e.start_time, e.end_time, e.expected_attendance
              FROM event e JOIN location l ON l.location_id = e.location_id"""
    if loc:
        return jsonify(db.sql(base + " WHERE l.location_name=%s ORDER BY e.start_time", (loc,)))
    return jsonify(db.sql(base + " ORDER BY e.start_time"))


@app.route('/api/admin/event', methods=['POST'])
def create_event():
    data = request.get_json(silent=True) or {}
    required = ['event_name', 'event_type', 'location_name', 'start_time', 'end_time', 'expected_attendance']
    for f in required:
        if f not in data:
            return jsonify({"error": f"Missing required field: {f}"}), 400
    loc = db.sql("SELECT location_id FROM location WHERE location_name=%s", (data['location_name'],), one=True)
    if not loc:
        return jsonify({"error": "Location not found"}), 404
    # Route through the atomic booking path so a concurrent admin can't slip a
    # conflicting event in between the check and the insert.
    conflicts = db.book_event_rooms(
        data['event_name'], data['event_type'],
        data['start_time'], data['end_time'],
        [{"location_name": data['location_name'], "assign": data['expected_attendance']}])
    if conflicts:
        return jsonify({"error": f"{data['location_name']} is already booked for an overlapping time."}), 409
    return jsonify({"scheduled": True}), 201


if __name__ == '__main__':
    # Local dev entry point. In production, gunicorn imports `app` directly
    # (see Dockerfile) and this block is not used. Debug mode exposes the
    # Werkzeug interactive debugger, which can execute code remotely, so it
    # is opt-in via FLASK_DEBUG=1 rather than always on.
    port = int(os.environ.get('PORT', 5000))
    debug = os.environ.get('FLASK_DEBUG', '').lower() in ('1', 'true', 'yes')
    host = os.environ.get('HOST', '127.0.0.1')
    app.run(host=host, port=port, debug=debug)
