#!/usr/bin/env python3
"""
Make Seminar Hall events look like real events.

During an event the hall fills well beyond a normal room, so its event stretches
should show 50-70 people (over the 30-client rated capacity -> genuinely Critical).

An "event stretch" = Seminar Hall samples that are already elevated (21-35 clients,
i.e. the sustained busy blocks on event days). Those get set to a realistic 50-70.
Normal quiet samples are left alone.

Idempotent: it only touches rows still in the original 21-35 range, so re-running
does not keep re-randomising already-bumped rows.

Run order:  load_ap_status.py -> seed_seminar_events.py -> recompute_congestion.py -> build_incidents.py
Standard library only.
"""

import random
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR.parent / "data"
DB_PATH = BASE_DIR.parent / "wifi_project.db"
random.seed(42)  # stable results across rebuilds


def main():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    ap = conn.execute("SELECT ap_id, ap_name FROM access_point WHERE ap_name LIKE '%SEMINARHALL%'").fetchone()
    if not ap:
        print("No Seminar Hall AP found; nothing to do.")
        return

    rows = conn.execute(
        "SELECT snapshot_id FROM ap_status_snapshot WHERE ap_id = ? AND clients BETWEEN 21 AND 35",
        (ap["ap_id"],),
    ).fetchall()

    updates = [(random.randint(50, 70), r["snapshot_id"]) for r in rows]
    conn.executemany("UPDATE ap_status_snapshot SET clients = ? WHERE snapshot_id = ?", updates)
    conn.commit()

    print(f"Seminar Hall ({ap['ap_name']}): bumped {len(updates)} event samples to 50-70 clients")
    r = conn.execute(
        "SELECT MIN(clients), MAX(clients) FROM ap_status_snapshot WHERE ap_id = ? AND clients >= 50",
        (ap["ap_id"],),
    ).fetchone()
    print(f"  event samples now range {r[0]}-{r[1]} clients")
    conn.close()


if __name__ == "__main__":
    main()
