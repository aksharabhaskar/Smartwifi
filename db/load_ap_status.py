#!/usr/bin/env python3
"""
Bulk loader for controller-side data.

Populates, in wifi_project.db (shared with the client program):
  - location          (one row per AP location; floor derived, lat/long left NULL)
  - access_point      (22 APs, static metadata only; live fields stripped)
  - status_lookup     (0 = Offline, 1 = Up)
  - ap_status_snapshot (trimmed to real columns: the ~15.8k historical rows)

Inputs (same folder):
  - access_point_table_seed.csv  (22 AP metadata rows from the controller)
  - AP_status.csv                (device, recorded_at, status_id, clients, usage, load_level, congestion_flag)

Standard library only.
"""

import csv
import re
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data"
DB_PATH = BASE_DIR.parent / "wifi_project.db"
AP_SEED_CSV = DATA_DIR / "access_point_table_seed.csv"
AP_STATUS_CSV = DATA_DIR / "AP_status.csv"

FLOOR_MAP = {"GF": "Ground Floor", "FF": "First Floor", "SF": "Second Floor", "BF": "Basement"}


def derive_floor_and_location(ap_name: str):
    """Pull floor code and a human location label out of the controller AP name.

    Examples:
      ISE-AE-GF-AP04-NEAR ISE109   -> (Ground Floor, NEAR ISE109)
      ISE-AE-FF-AP9-SEMINARHALL    -> (First Floor,  SEMINARHALL)
      ISE-AE-AP-SF-18-IS304        -> (Second Floor, IS304)
      ISE-AE-GF-AP17-ASL012 *      -> (Ground Floor, ASL012)
    """
    name = ap_name.strip().rstrip(" *").strip()
    floor = None
    for code, label in FLOOR_MAP.items():
        if re.search(rf"(^|-){code}(-|$)", name):
            floor = label
            break
    # location label = text after the AP-number token, if any
    m = re.search(r"AP\d+[-\s]+(.*)$", name)
    if m and m.group(1).strip():
        location = m.group(1).strip()
    else:
        # no descriptive tail (e.g. ISE-AE-AP-SF-12) -> use the last segment
        location = name.split("-")[-1].strip()
    return floor, location


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA foreign_keys = ON;")
    # location + access_point DDL kept identical to the client program so the
    # two scripts share one coherent database.
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS location (
        location_id INTEGER PRIMARY KEY AUTOINCREMENT,
        location_name TEXT UNIQUE NOT NULL,
        floor TEXT,
        latitude REAL,
        longitude REAL,
        description TEXT
    );

    CREATE TABLE IF NOT EXISTS access_point (
        ap_id INTEGER PRIMARY KEY AUTOINCREMENT,
        ap_name TEXT UNIQUE NOT NULL,
        bssid TEXT,
        ip_address TEXT,
        ap_type TEXT,
        serial_number TEXT,
        controller_name TEXT,
        group_name TEXT,
        folder_name TEXT,
        firmware_version TEXT,
        location_id INTEGER,
        threshold_id INTEGER,
        FOREIGN KEY (location_id) REFERENCES location(location_id)
    );

    CREATE TABLE IF NOT EXISTS status_lookup (
        status_id INTEGER PRIMARY KEY,
        status_name TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS ap_status_snapshot (
        snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
        ap_id INTEGER NOT NULL,
        recorded_at TEXT NOT NULL,
        status_id INTEGER,
        clients INTEGER,
        usage_mbps REAL,
        load_level TEXT,
        congestion_flag INTEGER,
        FOREIGN KEY (ap_id) REFERENCES access_point(ap_id),
        FOREIGN KEY (status_id) REFERENCES status_lookup(status_id)
    );

    -- hard guard against duplicate telemetry for the same AP at the same time
    CREATE UNIQUE INDEX IF NOT EXISTS ux_snapshot_ap_time
        ON ap_status_snapshot (ap_id, recorded_at);
    """)
    conn.execute("INSERT OR IGNORE INTO status_lookup (status_id, status_name) VALUES (0, 'Offline'), (1, 'Up')")
    conn.commit()


def get_or_create_location(conn, location_name, floor):
    row = conn.execute("SELECT location_id FROM location WHERE location_name = ?", (location_name,)).fetchone()
    if row:
        return row[0]
    cur = conn.execute(
        "INSERT INTO location (location_name, floor, latitude, longitude) VALUES (?, ?, NULL, NULL)",
        (location_name, floor),
    )
    return cur.lastrowid


def load_access_points(conn) -> dict:
    """Insert the 22 APs (static metadata only). Returns {ap_name: ap_id}."""
    with AP_SEED_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    name_to_id = {}
    for r in rows:
        ap_name = r["ap_name"].strip()
        floor, location_name = derive_floor_and_location(ap_name)
        location_id = get_or_create_location(conn, location_name, floor)

        existing = conn.execute("SELECT ap_id FROM access_point WHERE ap_name = ?", (ap_name,)).fetchone()
        if existing:
            name_to_id[ap_name] = existing[0]
            continue

        # Only static identity/metadata is kept. Live fields in the seed
        # (status, current_clients, current_usage, uptime, configuration_state)
        # are intentionally dropped -- they belong in ap_status_snapshot.
        cur = conn.execute(
            """INSERT INTO access_point
               (ap_name, bssid, ip_address, ap_type, serial_number,
                controller_name, group_name, folder_name, firmware_version, location_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (ap_name, None, r.get("ip_address"), r.get("ap_type"), r.get("serial_number"),
             r.get("controller_name"), r.get("group_name"), r.get("folder_name"),
             r.get("firmware_version"), location_id),
        )
        name_to_id[ap_name] = cur.lastrowid
    conn.commit()
    return name_to_id


def load_snapshots(conn, name_to_id: dict):
    """Stream AP_status.csv into ap_status_snapshot, joining device -> ap_id by name."""
    # fresh load: clear existing telemetry so re-running never doubles the table
    conn.execute("DELETE FROM ap_status_snapshot")
    conn.commit()
    inserted = 0
    unmatched = {}
    batch = []
    # csv handles the CRLF line endings in this file automatically.
    with AP_STATUS_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            device = r["device"].strip()
            ap_id = name_to_id.get(device)
            if ap_id is None:
                unmatched[device] = unmatched.get(device, 0) + 1
                continue
            batch.append((
                ap_id,
                r["recorded_at"].strip(),
                int(r["status_id"]) if r["status_id"] not in ("", None) else None,
                int(r["clients"]) if r["clients"] not in ("", None) else None,
                float(r["usage"]) if r["usage"] not in ("", None) else None,
                r["load_level"].strip() or None,
                int(r["congestion_flag"]) if r["congestion_flag"] not in ("", None) else None,
            ))
            if len(batch) >= 2000:
                conn.executemany(
                    """INSERT INTO ap_status_snapshot
                       (ap_id, recorded_at, status_id, clients, usage_mbps, load_level, congestion_flag)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""", batch)
                inserted += len(batch)
                batch = []
    if batch:
        conn.executemany(
            """INSERT INTO ap_status_snapshot
               (ap_id, recorded_at, status_id, clients, usage_mbps, load_level, congestion_flag)
               VALUES (?, ?, ?, ?, ?, ?, ?)""", batch)
        inserted += len(batch)
    conn.commit()
    return inserted, unmatched


def main():
    conn = sqlite3.connect(DB_PATH)
    init_schema(conn)
    name_to_id = load_access_points(conn)
    print(f"access_point: {len(name_to_id)} APs loaded")

    # APs that exist but produced no telemetry (e.g. recently rebooted)
    devices_with_data = {d.strip() for (d,) in conn.execute(
        "SELECT DISTINCT ap_name FROM access_point")} if False else None

    inserted, unmatched = load_snapshots(conn, name_to_id)
    print(f"ap_status_snapshot: {inserted} rows loaded")
    if unmatched:
        print("  UNMATCHED devices (no access_point row):")
        for d, n in unmatched.items():
            print(f"    {d}: {n} rows")

    # which APs got zero snapshots
    aps_no_data = conn.execute("""
        SELECT ap.ap_name FROM access_point ap
        LEFT JOIN ap_status_snapshot s ON s.ap_id = ap.ap_id
        WHERE s.snapshot_id IS NULL
    """).fetchall()
    if aps_no_data:
        print("  APs with no telemetry:", ", ".join(a[0] for a in aps_no_data))

    conn.close()


if __name__ == "__main__":
    main()
