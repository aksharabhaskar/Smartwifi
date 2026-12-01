#!/usr/bin/env python3
"""
Derive congestion_incident rows from historical ap_status_snapshot.

Groups consecutive congested snapshots (congestion_flag = 1) on the same AP into
a single incident. A run is broken by either a non-congested sample or a time gap
larger than one sampling interval (handles lunch breaks and day boundaries, so an
AP congested at 17:50 and again at 09:00 the next day is two incidents, not one).

For each incident it records: AP, location, start/end time, peak clients,
peak usage, severity (from the worst load_level in the run), and a notes line.

Re-runnable: clears its own previously generated rows (source_type='snapshot')
before inserting, so client-generated incidents (source_type='measurement') are
left untouched.

Standard library only.
"""

import sqlite3
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data"
DB_PATH = BASE_DIR.parent / "wifi_project.db"
TS_FMT = "%Y-%m-%d %H:%M:%S"
MAX_GAP_MIN = 15          # consecutive congested samples >15 min apart start a new incident
SEVERITY_RANK = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}


def worst_severity(load_levels):
    worst = max(load_levels, key=lambda x: SEVERITY_RANK.get(x, 0))
    # map AP load_level -> incident severity label
    return {"Critical": "Critical", "High": "High"}.get(worst, "Moderate")


def flush_incident(conn, ap_id, ap_name, location_id, run):
    """run = list of dicts for one congested stretch; insert one incident."""
    start = run[0]["recorded_at"]
    end = run[-1]["recorded_at"]
    peak_clients = max((r["clients"] or 0) for r in run)
    peak_usage = max((r["usage_mbps"] or 0.0) for r in run)
    severity = worst_severity([r["load_level"] for r in run if r["load_level"]])
    n = len(run)
    dur_min = int((datetime.strptime(end, TS_FMT) - datetime.strptime(start, TS_FMT)).total_seconds() // 60) + 10
    notes = (f"{n} consecutive congested samples (~{dur_min} min). "
             f"Peak {peak_clients} clients, peak {round(peak_usage, 2)} Mbps.")
    conn.execute(
        """INSERT INTO congestion_incident
           (source_type, source_ref_id, ap_name, location_id, start_time, end_time,
            trigger_metric, peak_value, severity, resolved_flag, notes)
           VALUES ('snapshot', ?, ?, ?, ?, ?, 'clients', ?, ?, 1, ?)""",
        (run[0]["snapshot_id"], ap_name, location_id, start, end,
         float(peak_clients), severity, notes),
    )


def main():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    # ensure the table exists (it's created by the client program; create a
    # compatible copy here so this script can run standalone too)
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS congestion_incident (
        incident_id INTEGER PRIMARY KEY AUTOINCREMENT,
        source_type TEXT NOT NULL,
        source_ref_id INTEGER,
        ap_name TEXT,
        location_id INTEGER,
        start_time TEXT NOT NULL,
        end_time TEXT,
        trigger_metric TEXT NOT NULL,
        peak_value REAL NOT NULL,
        severity TEXT NOT NULL,
        resolved_flag INTEGER NOT NULL DEFAULT 0,
        notes TEXT,
        FOREIGN KEY (location_id) REFERENCES location(location_id)
    );
    """)
    conn.execute("DELETE FROM congestion_incident WHERE source_type = 'snapshot'")

    aps = conn.execute("""
        SELECT ap.ap_id, ap.ap_name, ap.location_id
        FROM access_point ap
        ORDER BY ap.ap_id
    """).fetchall()

    total_incidents = 0
    for ap in aps:
        rows = conn.execute("""
            SELECT snapshot_id, recorded_at, clients, usage_mbps, load_level, congestion_flag
            FROM ap_status_snapshot
            WHERE ap_id = ?
            ORDER BY recorded_at
        """, (ap["ap_id"],)).fetchall()
        if not rows:
            continue

        run = []
        prev_t = None
        for r in rows:
            t = datetime.strptime(r["recorded_at"], TS_FMT)
            if r["congestion_flag"] == 1:
                if run and prev_t is not None and (t - prev_t).total_seconds() > MAX_GAP_MIN * 60:
                    # time jump -> close current incident, start a new one
                    flush_incident(conn, ap["ap_id"], ap["ap_name"], ap["location_id"], run)
                    total_incidents += 1
                    run = []
                run.append(dict(r))
            else:
                if run:
                    flush_incident(conn, ap["ap_id"], ap["ap_name"], ap["location_id"], run)
                    total_incidents += 1
                    run = []
            prev_t = t
        if run:
            flush_incident(conn, ap["ap_id"], ap["ap_name"], ap["location_id"], run)
            total_incidents += 1

    conn.commit()
    print(f"congestion_incident: {total_incidents} incidents generated from history")
    conn.close()


if __name__ == "__main__":
    main()
