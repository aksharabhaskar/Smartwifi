"""
Dual-database layer for SMART-WiFi.

  MySQL  -> all relational tables (access_point, location, event, threshold_profile,
            task_profile, ap_status_snapshot, congestion_incident, status_lookup)
  MongoDB-> client_measurement collection (document-shaped, append-only)

The backend imports from here. The one cross-DB flow is save_measurement():
a measurement is stored in Mongo, scored against the MySQL threshold, and a breach
is written back to MySQL as a congestion_incident.

Prereqs:  pip install pymysql pymongo
"""
import pymysql
import pymysql.cursors
from pymongo import MongoClient
from datetime import datetime

MYSQL = dict(host="localhost", user="root", password="YOUR_PASSWORD",
             database="smartwifi", charset="utf8mb4",
             cursorclass=pymysql.cursors.DictCursor, autocommit=True)
MONGO_URI = "mongodb://localhost:27017"
MONGO_DB = "smartwifi"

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


def get_threshold():
    return sql("SELECT * FROM threshold_profile ORDER BY threshold_id LIMIT 1", one=True)


def evaluate(metrics, thr):
    """Return (breached, trigger_metric, severity) for one measurement vs the threshold."""
    breached, trigger = False, None
    if metrics["latency_ms"] > thr["max_latency_ms"]:
        breached, trigger = True, "latency"
    elif metrics["packet_loss_pct"] > thr["max_packet_loss_pct"]:
        breached, trigger = True, "packet_loss"
    elif metrics["signal_dbm"] < thr["min_signal_dbm"]:
        breached, trigger = True, "signal"
    severity = None
    if breached:
        # simple severity: how far past latency, else High
        if trigger == "latency" and metrics["latency_ms"] > 1.5 * thr["max_latency_ms"]:
            severity = "Critical"
        elif trigger == "packet_loss" and metrics["packet_loss_pct"] > 1.5 * thr["max_packet_loss_pct"]:
            severity = "Critical"
        else:
            severity = "High"
    return breached, trigger, severity


def save_measurement(payload):
    """Cross-DB flow: store in Mongo, score vs MySQL threshold, log breach to MySQL."""
    thr = get_threshold()
    metrics = {k: float(payload[k]) for k in
               ("speed_mbps", "latency_ms", "jitter_ms", "packet_loss_pct",
                "signal_dbm", "signal_quality")}
    breached, trigger, severity = evaluate(metrics, thr)

    doc = {
        "client_id": payload.get("client_id"),
        "ap_name": payload.get("ap_name"),
        "location_name": payload.get("location_name"),
        "task_type_id": int(payload.get("task_type_id", 1)),
        "metrics": metrics,
        "gps": {"lat": payload.get("client_latitude"),
                "lon": payload.get("client_longitude"),
                "accuracy_m": payload.get("gps_accuracy_m")},
        "timestamp": datetime.utcnow(),
        "breached": breached, "trigger_metric": trigger, "severity": severity,
    }
    mid = measurements.insert_one(doc).inserted_id  # Mongo _id

    if breached:
        loc = sql("SELECT location_id FROM location WHERE location_name=%s",
                  (payload.get("location_name"),), one=True)
        peak = metrics["latency_ms"] if trigger == "latency" else \
               metrics["packet_loss_pct"] if trigger == "packet_loss" else metrics["signal_dbm"]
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
    for d in measurements.find({}, {"metrics": 1}):
        b, _, _ = evaluate(d["metrics"], thr)
        if b:
            n += 1
    return n


def worth_staying(measurement_id):
    """Score the stored measurement against every task_profile (the spot-check)."""
    from bson import ObjectId
    d = measurements.find_one({"_id": ObjectId(measurement_id)})
    if not d:
        return []
    m = d["metrics"]
    clamp = lambda x, a, b: max(a, min(b, x))
    comp = dict(s=clamp(m["speed_mbps"]/100, 0, 1), l=clamp(1-m["latency_ms"]/200, 0, 1),
                p=clamp(1-m["packet_loss_pct"]/5, 0, 1), j=clamp(1-m["jitter_ms"]/50, 0, 1),
                g=clamp((m["signal_dbm"]+100)/50, 0, 1))
    out = []
    for t in sql("SELECT * FROM task_profile ORDER BY task_type_id"):
        score = round((comp["s"]*t["speed_weight"] + comp["l"]*t["latency_weight"] +
                       comp["p"]*t["packet_loss_weight"] + comp["j"]*t["jitter_weight"] +
                       comp["g"]*t["signal_weight"]), 1)
        verdict = "Good here" if score >= 70 else "Usable" if score >= 55 else "Move elsewhere"
        out.append({"task_name": t["task_name"], "score": score, "verdict": verdict})
    return sorted(out, key=lambda r: -r["score"])
