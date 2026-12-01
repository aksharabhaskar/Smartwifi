#!/usr/bin/env python3
"""
Seed PLACEHOLDER rows into the two runtime tables (event, client_measurement)
so the application and its tests are not blocked on real data collection.

Everything inserted here is clearly tagged and easy to wipe:
  - events          : notes = 'PLACEHOLDER (synthetic seed)'
  - client rows     : client_id begins 'SEED-'
Re-runnable: it deletes its own tagged rows first, so it never piles up.

Reuses the client program's schema (init_db / seed_reference_data) so the
tables are created from ONE source of truth -- no duplicate DDL, no drift.

Run AFTER the loader pipeline. Standard library only.
"""

import random
import sqlite3
from pathlib import Path

from wifi_congestion_monitor import init_db, seed_reference_data  # single source of schema

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data"
DB_PATH = BASE_DIR.parent / "wifi_project.db"
random.seed(7)

# the 9 Seminar Hall event days the data already shows (>=50 clients)
EVENT_DAYS = [
    ("2026-10-01", "Placement Pre-talk", "Seminar", "10:00", "11:30"),
    ("2026-10-02", "Tech Workshop",      "Workshop", "10:00", "11:40"),
    ("2026-10-08", "Guest Lecture",      "Seminar", "10:00", "11:20"),
    ("2026-10-09", "Dept Symposium",     "Seminar", "10:40", "11:50"),
    ("2026-10-12", "Coding Bootcamp",    "Workshop", "14:00", "15:30"),
    ("2026-10-13", "Industry Session",   "Seminar", "14:00", "15:20"),
    ("2026-10-15", "Project Expo",       "Expo",    "14:00", "15:40"),
    ("2026-10-16", "Hackathon Kickoff",  "Workshop", "09:30", "11:30"),
    ("2026-10-19", "Alumni Talk",        "Seminar", "15:00", "16:10"),
]


def seed_events(conn):
    sem = conn.execute(
        "SELECT ap.ap_id, ap.location_id FROM access_point ap WHERE ap.ap_name LIKE '%SEMINARHALL%'"
    ).fetchone()
    if not sem:
        print("  (no Seminar Hall AP; skipping events)")
        return 0
    ap_id, loc_id = sem

    conn.execute("DELETE FROM event WHERE notes = 'PLACEHOLDER (synthetic seed)'")
    n = 0
    for day, name, etype, t_start, t_end in EVENT_DAYS:
        # tie expected attendance to the actual peak seen that day (falls back to 60)
        peak = conn.execute(
            "SELECT MAX(clients) FROM ap_status_snapshot WHERE ap_id=? AND recorded_at LIKE ?",
            (ap_id, f"{day}%"),
        ).fetchone()[0] or 60
        conn.execute(
            """INSERT INTO event (event_name, event_type, location_id, start_time, end_time,
                                  expected_attendance, notes)
               VALUES (?, ?, ?, ?, ?, ?, 'PLACEHOLDER (synthetic seed)')""",
            (name, etype, loc_id, f"{day} {t_start}:00", f"{day} {t_end}:00", int(peak)),
        )
        n += 1
    conn.commit()
    return n


def seed_measurements(conn):
    """A spread of plausible client-side readings across real APs/locations/tasks."""
    conn.execute("DELETE FROM client_measurement WHERE client_id LIKE 'SEED-%'")

    aps = conn.execute(
        "SELECT ap_id, ap_name, location_id FROM access_point ORDER BY ap_id LIMIT 12"
    ).fetchall()
    tasks = [r[0] for r in conn.execute("SELECT task_type_id FROM task_profile").fetchall()]
    locnames = {lid: name for lid, name in conn.execute("SELECT location_id, location_name FROM location")}

    n = 0
    for i, (ap_id, ap_name, loc_id) in enumerate(aps, start=1):
        # plausible ranges; a couple deliberately poor so F1 shows "Move elsewhere"
        poor = (i % 5 == 0)
        speed = random.uniform(5, 15) if poor else random.uniform(20, 80)
        latency = random.uniform(120, 200) if poor else random.uniform(20, 70)
        jitter = random.uniform(20, 40) if poor else random.uniform(3, 15)
        ploss = random.uniform(1.5, 4) if poor else random.uniform(0, 0.8)
        signal = random.uniform(-85, -72) if poor else random.uniform(-68, -50)
        squal = random.uniform(20, 45) if poor else random.uniform(60, 90)
        ts = f"2026-10-{random.randint(13,19):02d} {random.randint(9,17):02d}:{random.choice(['00','10','20','30','40','50'])}:00"
        conn.execute(
            """INSERT INTO client_measurement
               (timestamp, client_id, location_id, ap_id, task_type_id, speed_mbps, latency_ms,
                jitter_ms, packet_loss_pct, signal_dbm, signal_quality, current_ap_name,
                current_location_name, client_latitude, client_longitude, gps_accuracy_m)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, NULL)""",
            (ts, f"SEED-{i:02d}", loc_id, ap_id, random.choice(tasks),
             round(speed, 1), round(latency, 1), round(jitter, 1), round(ploss, 2),
             round(signal, 1), round(squal, 1), ap_name, locnames.get(loc_id)),
        )
        n += 1
    conn.commit()
    return n


def main():
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)            # ensures event + client_measurement exist (one source of schema)
    seed_reference_data(conn)
    ne = seed_events(conn)
    nm = seed_measurements(conn)
    print(f"Seeded {ne} placeholder events and {nm} placeholder client measurements.")
    print("  wipe later with: DELETE FROM event WHERE notes='PLACEHOLDER (synthetic seed)';")
    print("                   DELETE FROM client_measurement WHERE client_id LIKE 'SEED-%';")
    conn.close()


if __name__ == "__main__":
    main()
