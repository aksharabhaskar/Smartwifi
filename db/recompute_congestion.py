#!/usr/bin/env python3
"""
Replace the inherited synthetic congestion_flag / load_level with a consistent,
threshold-based definition that every incident can be explained by.

Rule (the only rated limit we actually have is client capacity):
    capacity      = threshold_profile.max_connected_users   (default 30)
    utilization   = clients / capacity
    load_level:
        Offline   if the AP was down (status_id = 0)
        Low       utilization < 40%
        Medium    40% <= utilization < 70%
        High      70% <= utilization < 90%
        Critical  utilization >= 90%
    congestion_flag = 1  when load_level is High or Critical  (>= 70% of capacity)

usage_mbps is left untouched -- it is reported throughput, not a rated limit, so
it does not enter the congestion rule.

Run order:  load_ap_status.py  ->  recompute_congestion.py  ->  build_incidents.py
Standard library only.
"""

import csv
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data"
DB_PATH = BASE_DIR.parent / "wifi_project.db"
THRESHOLD_SEED = DATA_DIR / "threshold_profile_seed.csv"
DEFAULT_CAPACITY = 30


def ensure_threshold_profile(conn) -> int:
    """Make sure threshold_profile exists and return max_connected_users."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS threshold_profile (
            threshold_id INTEGER PRIMARY KEY,
            profile_name TEXT NOT NULL,
            ap_model TEXT NOT NULL,
            max_connected_users INTEGER NOT NULL,
            max_bandwidth_utilization_pct REAL NOT NULL,
            max_airtime_utilization_pct REAL NOT NULL,
            max_channel_utilization_pct REAL NOT NULL,
            max_latency_ms REAL NOT NULL,
            max_packet_loss_pct REAL NOT NULL,
            min_signal_dbm REAL NOT NULL,
            notes TEXT
        );
    """)
    row = conn.execute("SELECT max_connected_users FROM threshold_profile ORDER BY threshold_id LIMIT 1").fetchone()
    if row:
        return int(row[0])
    # seed it from the CSV if the table is empty
    if THRESHOLD_SEED.exists():
        with THRESHOLD_SEED.open("r", encoding="utf-8-sig", newline="") as f:
            r = next(csv.DictReader(f))
        conn.execute(
            """INSERT INTO threshold_profile
               (threshold_id, profile_name, ap_model, max_connected_users, max_bandwidth_utilization_pct,
                max_airtime_utilization_pct, max_channel_utilization_pct, max_latency_ms, max_packet_loss_pct,
                min_signal_dbm, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (int(r["threshold_id"]), r["profile_name"], r["ap_model"], int(r["max_connected_users"]),
             float(r["max_bandwidth_utilization_pct"]), float(r["max_airtime_utilization_pct"]),
             float(r["max_channel_utilization_pct"]), float(r["max_latency_ms"]),
             float(r["max_packet_loss_pct"]), float(r["min_signal_dbm"]), r.get("notes", "")),
        )
        conn.commit()
        return int(r["max_connected_users"])
    # last resort
    conn.execute(
        """INSERT INTO threshold_profile VALUES
           (1,'Aruba AP 515 Default','Aruba AP 515',?,75,80,70,120,2.0,-70,'default')""",
        (DEFAULT_CAPACITY,),
    )
    conn.commit()
    return DEFAULT_CAPACITY


def classify(clients, status_id, capacity):
    if status_id == 0:
        return "Offline", 0
    ratio = (clients or 0) / capacity
    if ratio < 0.40:
        return "Low", 0
    if ratio < 0.70:
        return "Medium", 0
    if ratio < 0.90:
        return "High", 1
    return "Critical", 1


def main():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    capacity = ensure_threshold_profile(conn)
    print(f"Using rated capacity = {capacity} clients (from threshold_profile)")

    rows = conn.execute("SELECT snapshot_id, clients, status_id FROM ap_status_snapshot").fetchall()
    updates = []
    for r in rows:
        level, flag = classify(r["clients"], r["status_id"], capacity)
        updates.append((level, flag, r["snapshot_id"]))
    conn.executemany(
        "UPDATE ap_status_snapshot SET load_level = ?, congestion_flag = ? WHERE snapshot_id = ?",
        updates,
    )
    conn.commit()

    cong = conn.execute("SELECT COUNT(*) FROM ap_status_snapshot WHERE congestion_flag = 1").fetchone()[0]
    print(f"Recomputed {len(updates)} rows. Congested now: {cong}")
    for r in conn.execute("SELECT load_level, COUNT(*) c FROM ap_status_snapshot GROUP BY load_level ORDER BY c DESC"):
        print(f"  {r['load_level']:<9} {r['c']}")
    conn.close()


if __name__ == "__main__":
    main()
