"""
Dual-database layer for SMART-WiFi.

  MySQL  -> all relational tables (access_point, location, event, threshold_profile,
            task_profile, ap_status_snapshot, congestion_incident, status_lookup)
  MongoDB-> client_measurement collection (document-shaped, append-only)

The backend imports from here. The one cross-DB flow is save_measurement():
a measurement is stored in Mongo, scored against the MySQL threshold, and a breach
is written back to MySQL as a congestion_incident.

Live scoring uses the 3 browser-measurable metrics: latency, jitter, throughput.
(signal strength and packet loss are not browser-measurable and are no longer
part of the live breach logic.)

Prereqs:  pip install pymysql pymongo
"""
import os
import pymysql
import pymysql.cursors
import math
from pymongo import MongoClient
from datetime import datetime

# Credentials come from the environment, with local-dev fallbacks so nothing
# changes when you run locally. In the cloud, set these as env vars instead.
MYSQL = dict(
    user=os.environ.get("MYSQL_USER", "root"),
    password=os.environ.get("MYSQL_PASSWORD", "smartwifi123"),
    database=os.environ.get("MYSQL_DB", "smartwifi"),
    charset="utf8mb4",
    cursorclass=pymysql.cursors.DictCursor,
    autocommit=True,
)
# Cloud Run reaches Cloud SQL over a Unix socket (/cloudsql/<instance>);
# locally we use host:port TCP. Set MYSQL_SOCKET in the cloud to switch.
_socket = os.environ.get("MYSQL_SOCKET")
if _socket:
    MYSQL["unix_socket"] = _socket
else:
    MYSQL["host"] = os.environ.get("MYSQL_HOST", "localhost")
    MYSQL["port"] = int(os.environ.get("MYSQL_PORT", "3306"))

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB = os.environ.get("MONGO_DB", "smartwifi")

_mongo = MongoClient(MONGO_URI)
measurements = _mongo[MONGO_DB]["client_measurement"]


def sql(query, params=None, one=False):
    """Run a SELECT and return dict rows (or a single row with one=True)."""
    conn = pymysql.connect(**MYSQL)
    try:
        with conn.cursor() as cur:
            cur.execute(query, params or ())
            return cur.fetchone() if one else cur.fetchall()
    finally:
        conn.close()


def execute(query, params=None):
    """Run an INSERT/UPDATE/DELETE; return lastrowid."""
    conn = pymysql.connect(**MYSQL)
    try:
        with conn.cursor() as cur:
            cur.execute(query, params or ())
            return cur.lastrowid
    finally:
        conn.close()


def _metrics_of(doc):
    """Read the 3 live metrics whether they're nested under doc['metrics']
    (backend-written) or flat at top level (raw-imported seed)."""
    src = doc.get("metrics") or doc
    return {
        "latency_ms": float(src.get("latency_ms", 0) or 0),
        "jitter_ms":  float(src.get("jitter_ms", 0) or 0),
        "speed_mbps": float(src.get("speed_mbps", 0) or 0),
    }


def get_threshold():
    return sql("SELECT * FROM threshold_profile ORDER BY threshold_id LIMIT 1", one=True)


# Normalization anchors (a metric at/after this value scores 0; perfect scores 1).
# Shared with worth_staying so the whole system speaks one language.
_SPEED_FULL = 100.0   # Mbps considered "full marks"
_LATENCY_ZERO = 200.0 # ms at which latency score hits 0
_JITTER_ZERO = 50.0   # ms at which jitter score hits 0
HEALTH_WEIGHTS = {"speed": 0.3, "latency": 0.5, "jitter": 0.2}


def _components(m):
    """Each metric -> 0..1 where 1 is ideal."""
    clamp = lambda x, a, b: max(a, min(b, x))
    return {
        "speed":   clamp(m.get("speed_mbps", 0) / _SPEED_FULL, 0, 1),
        "latency": clamp(1 - m.get("latency_ms", 0) / _LATENCY_ZERO, 0, 1),
        "jitter":  clamp(1 - m.get("jitter_ms", 0) / _JITTER_ZERO, 0, 1),
    }


def health_score(m):
    """Single 0..100 quality score blending all three metrics."""
    c = _components(m)
    return round(100 * sum(c[k] * HEALTH_WEIGHTS[k] for k in c), 1)


def evaluate(metrics, thr):
    """Composite scoring: breach if the blended health score falls below the cutoff.
    Returns (breached, primary_weak_metric, severity, health)."""
    min_health = float((thr or {}).get("min_health_score", 40) or 40)
    health = health_score(metrics)
    breached = health < min_health
    trigger, severity = None, None
    if breached:
        c = _components(metrics)
        trigger = min(c, key=c.get)          # the metric dragging it down most
        severity = "Critical" if health < 0.5 * min_health else "High"
    return breached, trigger, severity, health


def register_student(student_id):
    """Ensure the student exists in MySQL exactly once (PK enforces uniqueness)."""
    if not student_id:
        return
    try:
        execute("INSERT IGNORE INTO student (student_id) VALUES (%s)", (student_id,))
    except Exception:
        pass  # table not created yet — measurement still proceeds


def save_measurement(payload):
    """Cross-DB flow: store in Mongo, score vs MySQL threshold, log breach to MySQL."""
    thr = get_threshold()
    metrics = {k: float(payload[k]) for k in
               ("speed_mbps", "latency_ms", "jitter_ms")}
    breached, trigger, severity, health = evaluate(metrics, thr)

    student_id = payload.get("student_id") or payload.get("client_id")
    register_student(student_id)

    doc = {
        "client_id": payload.get("client_id"),
        "student_id": student_id,
        "ap_name": payload.get("ap_name"),
        "location_name": payload.get("location_name"),
        "task_type_id": int(payload.get("task_type_id", 1)),
        "metrics": metrics,
        "gps": {"lat": payload.get("client_latitude"),
                "lon": payload.get("client_longitude"),
                "accuracy_m": payload.get("gps_accuracy_m")},
        "timestamp": datetime.utcnow(),
        "breached": breached, "trigger_metric": trigger, "severity": severity,
        "health_score": health,
    }
    mid = measurements.insert_one(doc).inserted_id  # Mongo _id

    if breached:
        loc = sql("SELECT location_id FROM location WHERE location_name=%s",
                  (payload.get("location_name"),), one=True)
        peak = {"latency": metrics["latency_ms"], "speed": metrics["speed_mbps"],
                "jitter": metrics["jitter_ms"]}.get(trigger, metrics["latency_ms"])
        execute(
            """INSERT INTO congestion_incident
               (source_type, source_ref_id, ap_name, location_id, start_time,
                trigger_metric, peak_value, severity, resolved_flag, notes)
               VALUES ('measurement', %s, %s, %s, %s, %s, %s, %s, 0, %s)""",
            (str(mid), payload.get("ap_name"), loc["location_id"] if loc else None,
             datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S"),
             trigger, peak, severity,
             f"Client {payload.get('client_id')} breached {trigger}"))
    return str(mid), breached


def count_breached():
    """Re-evaluate all Mongo measurements against the current threshold."""
    thr = get_threshold()
    n = 0
    for d in measurements.find():
        b, _, _, _ = evaluate(_metrics_of(d), thr)
        if b:
            n += 1
    return n


def list_incidents():
    """Breached measurements, re-evaluated live against the current threshold,
    flattened to the shape the frontend expects. Newest first."""
    thr = get_threshold()
    # Each room has exactly one AP, so when a measurement didn't store ap_name
    # (e.g. seed data), fall back to the AP that serves that location.
    ap_by_loc = {r["location_name"]: r["ap_name"] for r in sql(
        """SELECT l.location_name, ap.ap_name
           FROM access_point ap JOIN location l ON l.location_id = ap.location_id""")}
    out = []
    for d in measurements.find():
        m = _metrics_of(d)
        b, trig, sev, health = evaluate(m, thr)
        if not b:
            continue
        ts = d.get("timestamp") or d.get("collected_at")
        ts_str = ts.strftime("%Y-%m-%d %H:%M:%S") if hasattr(ts, "strftime") else str(ts)
        out.append({
            "measurement_id": str(d["_id"]),
            "location_name": d.get("location_name"),
            "ap_name": d.get("ap_name") or ap_by_loc.get(d.get("location_name")),
            "timestamp": ts_str,
            "latency_ms": m["latency_ms"],
            "jitter_ms": m["jitter_ms"],
            "speed_mbps": m["speed_mbps"],
            "health_score": health,
            "trigger_metric": trig,
            "severity": sev,
            "breached": 1,
        })
    out.sort(key=lambda r: r["timestamp"], reverse=True)
    return out


def get_measurement(measurement_id):
    """Fetch one measurement document by its Mongo id."""
    from bson import ObjectId
    try:
        return measurements.find_one({"_id": ObjectId(measurement_id)})
    except Exception:
        return None


def worth_staying(measurement_id):
    """Score the stored measurement against every task_profile (the spot-check)."""
    from bson import ObjectId
    d = measurements.find_one({"_id": ObjectId(measurement_id)})
    if not d:
        return []
    m = _metrics_of(d)
    clamp = lambda x, a, b: max(a, min(b, x))
    comp = dict(s=clamp(m["speed_mbps"]/100, 0, 1),
                l=clamp(1 - m["latency_ms"]/200, 0, 1),
                j=clamp(1 - m["jitter_ms"]/50, 0, 1))
    out = []
    for t in sql("SELECT * FROM task_profile ORDER BY task_type_id"):
        w_s, w_l, w_j = t["speed_weight"], t["latency_weight"], t["jitter_weight"]
        wsum = (w_s + w_l + w_j) or 1
        score = round(100 * (comp["s"]*w_s + comp["l"]*w_l + comp["j"]*w_j) / wsum, 1)
        verdict = "Good here" if score >= 70 else "Usable" if score >= 55 else "Move elsewhere"
        out.append({"task_type_id": t["task_type_id"], "task_name": t["task_name"],
                    "score": score, "verdict": verdict})
    return sorted(out, key=lambda r: -r["score"])


# ============================================================
# AP RECOMMENDER  — nearest rooms by coordinates, ranked by
# live student reports, falling back to historical usual-load.
# ============================================================
def _haversine_m(lat1, lon1, lat2, lon2):
    """Great-circle distance in metres between two lat/long points."""
    R = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * R * math.asin(math.sqrt(a))


def _doc_time(d):
    """Sortable timestamp from either a backend doc ('timestamp' datetime)
    or a raw-imported seed doc ('collected_at' string)."""
    t = d.get("timestamp")
    if hasattr(t, "strftime"):
        return t
    s = d.get("collected_at") or ""
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return datetime.min


def _latest_health(location_name):
    """Health score of the most recent live measurement at a location, or None."""
    docs = list(measurements.find({"location_name": location_name}))
    if not docs:
        return None
    latest = max(docs, key=_doc_time)
    return health_score(_metrics_of(latest))


def nearby_aps(location_name, limit=6):
    """Rooms nearest to location_name, each tagged with its quality:
    a live student report's health score when one exists, otherwise the
    historical usual-load for that room (clearly labelled as fallback)."""
    origin = sql("""SELECT location_id, location_name, latitude, longitude
                    FROM location WHERE location_name=%s""", (location_name,), one=True)
    if not origin or origin["latitude"] is None:
        return {"origin": location_name, "rooms": []}
    olat, olon = float(origin["latitude"]), float(origin["longitude"])

    others = sql("""SELECT location_name, latitude, longitude FROM location
                    WHERE location_name<>%s AND latitude IS NOT NULL""", (location_name,))

    # historical usual-load per location (fallback quality signal)
    usual_rows = sql("""SELECT l.location_name, ROUND(AVG(s.clients),1) AS avg_clients
                        FROM ap_status_snapshot s
                        JOIN access_point ap ON ap.ap_id = s.ap_id
                        JOIN location l      ON l.location_id = ap.location_id
                        GROUP BY l.location_name""")
    usual = {r["location_name"]: (float(r["avg_clients"]) if r["avg_clients"] is not None else None)
             for r in usual_rows}
    cap_row = sql("SELECT max_connected_users AS c FROM threshold_profile LIMIT 1", one=True)
    cap = float(cap_row["c"]) if cap_row and cap_row.get("c") else 30.0

    rooms = []
    for o in others:
        dist = _haversine_m(olat, olon, float(o["latitude"]), float(o["longitude"]))
        nm = o["location_name"]
        h = _latest_health(nm)
        u = usual.get(nm)
        # ONE consistent 0..100 network-quality score per room:
        # live health when we have a recent report, else derived from how busy
        # the room usually is (quieter = better). None only when we have neither.
        if h is not None:
            network = h
        elif u is not None and cap:
            network = round(100 * max(0.0, 1 - min(u / cap, 1)), 1)
        else:
            network = None
        # No blank nodes on the map: skip any room we have no signal for at all.
        if network is None:
            continue
        quality = ("Good" if network >= 60 else "Fair" if network >= 40 else "Poor")
        rooms.append({"location_name": nm, "distance_m": round(dist),
                      "network": round(network), "quality": quality})

    rooms.sort(key=lambda r: r["distance_m"])
    rooms = rooms[:limit]

    # recommend the nearest room with the best network quality
    if rooms:
        best = max(rooms, key=lambda r: r["network"])
        for r in rooms:
            r["recommended"] = (r is best)

    return {"origin": location_name, "origin_lat": olat, "origin_lon": olon, "rooms": rooms}


# ============================================================
# TASK-AWARE EVENT PLANNER — split attendees across rooms by
# capacity AND how well each room suits the event's task type.
# Live measurements give true per-task fitness; rooms without a
# live report fall back to historical usual-load (busy = worse).
# ============================================================
def _latest_metrics(location_name):
    """The 3 metrics from the most recent live measurement at a location, or None."""
    docs = list(measurements.find({"location_name": location_name}))
    if not docs:
        return None
    return _metrics_of(max(docs, key=_doc_time))


def _task_fit(metrics, tw):
    """0..100 fitness of a room's live metrics for one task's weighting."""
    clamp = lambda x, a, b: max(a, min(b, x))
    s = clamp(metrics["speed_mbps"] / _SPEED_FULL, 0, 1)
    l = clamp(1 - metrics["latency_ms"] / _LATENCY_ZERO, 0, 1)
    j = clamp(1 - metrics["jitter_ms"] / _JITTER_ZERO, 0, 1)
    w_s, w_l, w_j = float(tw["speed_weight"]), float(tw["latency_weight"]), float(tw["jitter_weight"])
    wsum = (w_s + w_l + w_j) or 1
    return round(100 * (s * w_s + l * w_l + j * w_j) / wsum, 1)


def busy_locations(start_dt, end_dt):
    """Names of rooms that already have an event overlapping [start_dt, end_dt)."""
    rows = sql("""SELECT DISTINCT l.location_name
                  FROM event e JOIN location l ON l.location_id = e.location_id
                  WHERE e.start_time < %s AND e.end_time > %s""", (end_dt, start_dt))
    return {r["location_name"] for r in rows}


# Event types the admin can schedule, ordered by how much they need good wifi.
# priority 1 = most wifi-critical; 6 = most tolerant.
EVENT_TYPES = [
    {"key": "assessment", "name": "Online Assessment", "priority": 1, "wifi": "needs the strongest wifi"},
    {"key": "quiz",       "name": "Quiz",              "priority": 2, "wifi": "needs strong wifi"},
    {"key": "interview",  "name": "Placement Interview","priority": 3, "wifi": "needs reliable wifi"},
    {"key": "contest",    "name": "Coding Contest",    "priority": 4, "wifi": "decent wifi is enough"},
    {"key": "hackathon",  "name": "Hackathon",         "priority": 5, "wifi": "runs for hours — tolerates weaker wifi"},
    {"key": "handson",    "name": "Hands-on Lab",      "priority": 6, "wifi": "flexible — fine on weaker-wifi rooms"},
]
_EVENT_BY_KEY = {e["key"]: e for e in EVENT_TYPES}


def _room_network(location_name, usual, cap):
    """One 0..100 network score for a room: live health if measured, else derived
    from how busy it usually is (quieter = better). None if no data at all."""
    m = _latest_metrics(location_name)
    if m:
        return health_score(m)
    if usual is not None and cap:
        return round(100 * max(0.0, 1 - min(usual / cap, 1)), 1)
    return None


def allocate_event(event_key, attendees, hour, start_dt, end_dt):
    """Spread `attendees` across free rooms, packed toward capacity. High-priority
    events take the best-wifi rooms first; a Hackathon takes the weakest acceptable
    rooms first, conserving the good ones for wifi-critical events. Rooms already
    booked by an overlapping event are off-limits (isolation)."""
    ev = _EVENT_BY_KEY.get(event_key) or EVENT_TYPES[0]
    busy = busy_locations(start_dt, end_dt)
    rows = sql("""SELECT location_name, avg_clients, capacity
                  FROM v_usual_load_by_hour WHERE hour=%s""", (hour,))

    cand = []
    for r in rows:
        nm = r["location_name"]
        cap = int(float(r["capacity"] or 0))
        if nm in busy or cap <= 0:
            continue
        usual = float(r["avg_clients"] or 0)
        net = _room_network(nm, usual, cap)
        cand.append({"location_name": nm, "capacity": cap,
                     "usual": round(usual), "network": net if net is not None else 0})

    # Low-priority events (Hackathon, Hands-on Lab) fill the weakest acceptable rooms
    # first, conserving the good-wifi rooms for exams/quizzes/interviews. Others best first.
    conserve = ev["priority"] >= 5
    cand.sort(key=lambda x: (x["network"] if conserve else -x["network"]))

    remaining, split = attendees, []
    for r in cand:
        if remaining <= 0:
            break
        take = min(r["capacity"], remaining)
        if take <= 0:
            continue
        split.append({"location_name": r["location_name"], "assign": take,
                      "capacity": r["capacity"], "network": r["network"]})
        remaining -= take

    return {"event": ev["name"], "event_key": ev["key"], "priority": ev["priority"],
            "wifi": ev["wifi"], "attendees": attendees, "placed": attendees - remaining,
            "unplaceable": max(0, remaining), "rooms": split, "feasible": remaining <= 0,
            "free_rooms": len(cand)}


def plan_event(hour, total, task_type_id):
    """Distribute `total` attendees across rooms at `hour`, biased toward rooms
    that both have free capacity and suit the given task. Returns the same shape
    the planner UI expects, plus per-room fit + data source."""
    rows = sql("""SELECT location_name, avg_clients, capacity
                  FROM v_usual_load_by_hour WHERE hour=%s
                  ORDER BY avg_clients ASC""", (hour,))
    if not rows:
        return None
    tw = sql("SELECT * FROM task_profile WHERE task_type_id=%s", (task_type_id,), one=True) \
         or sql("SELECT * FROM task_profile ORDER BY task_type_id LIMIT 1", one=True)
    task_name = tw["task_name"] if tw else ""

    rooms, total_weight, total_headroom = [], 0.0, 0.0
    for r in rows:
        cap = float(r["capacity"] or 0)
        usual = float(r["avg_clients"] or 0)
        head = max(0.0, cap - usual)
        if head <= 0:
            continue
        m = _latest_metrics(r["location_name"])
        if m:
            fit, source = _task_fit(m, tw), "live"
        else:  # fallback: quieter room = better experience (load only, not task-specific)
            fit = round(100 * max(0.0, 1 - (usual / cap if cap else 0)), 1)
            source = "usual"
        # headroom drives the split (no overload); fit tilts attendees toward suited rooms
        weight = head * (0.4 + 0.6 * fit / 100.0)
        rooms.append({"location_name": r["location_name"], "usual": round(usual, 1),
                      "capacity": cap, "headroom": head, "fit": fit, "source": source,
                      "weight": weight, "assign": 0})
        total_weight += weight
        total_headroom += head

    if not rooms:
        return {"feasible": False, "unplaceable": total, "rooms": [], "task_name": task_name}

    if total > total_headroom:
        for rm in rooms:
            rm["assign"] = rm["headroom"]
        feasible, unplaceable = False, round(total - total_headroom, 1)
    else:
        placed = 0
        for rm in rooms:
            rm["assign"] = min(rm["headroom"],
                               round(total * rm["weight"] / total_weight) if total_weight else 0)
            placed += rm["assign"]
        leftover = total - placed
        for rm in sorted(rooms, key=lambda x: -x["fit"]):   # spare seats to best-fit rooms
            if leftover <= 0:
                break
            add = min(rm["headroom"] - rm["assign"], leftover)
            if add > 0:
                rm["assign"] += add
                leftover -= add
        feasible, unplaceable = True, 0

    out = []
    for rm in rooms:
        if rm["assign"] > 0:
            res = rm["usual"] + rm["assign"]
            pct = res / rm["capacity"] if rm["capacity"] else 0
            status = "Critical" if pct >= 0.9 else "High" if pct >= 0.7 else "Medium" if pct >= 0.4 else "Low"
            out.append({"location_name": rm["location_name"], "assign": int(rm["assign"]),
                        "usual": rm["usual"], "capacity": int(rm["capacity"]),
                        "resulting": round(res, 1),
                        "fit": rm["fit"], "source": rm["source"], "status": status})
    out.sort(key=lambda r: -r["assign"])
    return {"feasible": feasible, "unplaceable": unplaceable, "rooms": out, "task_name": task_name}


# ============================================================
# ADMIN DASHBOARD FEEDS — AP map + network score, the clients
# time-series behind the gradient chart, and the KPI row.
# Everything here returns WHOLE-NUMBER client counts.
# ============================================================
def _load_by_location():
    """Per-location usual-client count + capacity, read from v_usual_load_by_hour
    (which exposes both). Used because v_ap_map does not carry these columns."""
    rows = sql("""SELECT location_name,
                         ROUND(AVG(avg_clients), 1) AS usual,
                         MAX(capacity)             AS cap
                  FROM v_usual_load_by_hour
                  GROUP BY location_name""")
    out = {}
    for r in rows:
        out[r["location_name"]] = (
            float(r["usual"]) if r["usual"] is not None else None,
            int(float(r["cap"])) if r["cap"] is not None else 0,
        )
    return out


def ap_map_with_network(for_topology=False):
    """Every AP with a whole-number usual-client count and one 0..100 network
    score (live health when measured, else derived from usual load). Adds a
    'consistently_busy' flag for rooms sitting at 70%+ of capacity. This is the
    single feed behind the topology map and the Busiest-APs table."""
    rows = sql("SELECT * FROM v_ap_map")
    load = _load_by_location()
    out = []
    for r in rows:
        nm = r.get("location_name")
        usual_raw, cap = load.get(nm, (None, 0))
        # fall back to the view's own columns if the hourly view had nothing
        if usual_raw is None and r.get("avg_clients") is not None:
            usual_raw = float(r.get("avg_clients"))
        if not cap:
            cap = int(float(r.get("capacity") or 0))
        usual = int(round(usual_raw)) if usual_raw is not None else None
        net = _room_network(nm, float(usual_raw or 0), cap)
        pct = round(100 * usual / cap) if (cap and usual is not None) else None
        out.append({
            "ap_name": r.get("ap_name"),
            "location_name": nm,
            "floor": r.get("floor"),
            "usual_clients": usual,                      # whole number
            "capacity": cap,                             # seats
            "pct_capacity": pct,                         # %
            "network": int(round(net)) if net is not None else None,  # /100
            "consistently_busy": bool(cap and usual is not None and usual >= 0.7 * cap),
        })
    # Busiest first (table default); topology callers can re-sort as needed.
    out.sort(key=lambda x: (x["usual_clients"] is None, -(x["usual_clients"] or 0)))
    return out


def clients_timeseries():
    """Real time-series behind the 'Clients over time' gradient chart and the two
    companion small-multiples. One point per recorded snapshot time: total clients
    connected across all APs, plus the fleet capacity so the UI can draw utilisation.
    Also returns a health series from live measurements (may be sparse)."""
    rows = sql("""SELECT recorded_at, SUM(clients) AS clients
                  FROM ap_status_snapshot
                  GROUP BY recorded_at ORDER BY recorded_at""")
    points = []
    for r in rows:
        t = r["recorded_at"]
        label = t.strftime("%H:%M") if hasattr(t, "strftime") else str(t)[-8:-3]
        points.append({"t": label, "clients": int(round(float(r["clients"] or 0)))})

    capacity_total = int(sum(c for (_u, c) in _load_by_location().values()))

    # health over time from live measurements, bucketed by hour (sparse is fine)
    buckets = {}
    for d in measurements.find():
        t = _doc_time(d)
        key = t.strftime("%H:%M") if hasattr(t, "strftime") else None
        if not key:
            continue
        buckets.setdefault(key, []).append(health_score(_metrics_of(d)))
    health = [{"t": k, "health": int(round(sum(v) / len(v)))}
              for k, v in sorted(buckets.items())]

    return {"points": points, "capacity_total": capacity_total, "health": health}


def admin_kpis():
    """The four KPI tiles: clients online now, APs total/healthy, open incidents,
    and average network health. Whole numbers throughout."""
    aps = ap_map_with_network()
    aps_total = len(aps)
    scored = [a["network"] for a in aps if a["network"] is not None]
    aps_healthy = sum(1 for n in scored if n >= 60)
    avg_health = int(round(sum(scored) / len(scored))) if scored else None

    row = sql("""SELECT SUM(clients) AS c FROM ap_status_snapshot
                 WHERE recorded_at=(SELECT MAX(recorded_at) FROM ap_status_snapshot)""", one=True)
    clients_online = int(round(float(row["c"]))) if row and row.get("c") is not None else 0

    return {"clients_online": clients_online, "aps_total": aps_total,
            "aps_healthy": aps_healthy, "open_incidents": count_breached(),
            "avg_health": avg_health}
