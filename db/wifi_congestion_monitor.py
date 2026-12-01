#!/usr/bin/env python3
"""
WiFi Client Measurement Collector (offline / file-based)

Collects client-side measurements and APPENDS each one as a line to a local
JSON file (collected_measurements.jsonl). No database needed — run it anywhere
(e.g. walking around campus with no containers running). Import the file into
MongoDB later with import_measurements.py.

Each run lets you record as many measurements as you want in one session.
Uses only the Python standard library.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent
OUT_FILE = BASE_DIR.parent / "collected_measurements.jsonl"

TASKS = [
    (1, "Browsing"),
    (2, "Coding"),
    (3, "Online Interview"),
    (4, "Video Call"),
    (5, "Assignment Upload"),
    (6, "Coding Contest"),
]


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def prompt_text(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{label}{suffix}: ").strip()
    return value if value else default


def prompt_float(label: str, default: Optional[float] = None) -> Optional[float]:
    while True:
        raw = input(f"{label}{f' [{default}]' if default is not None else ''}: ").strip()
        if not raw:
            return default
        try:
            return float(raw)
        except ValueError:
            print("  Please enter a valid number.")


def prompt_int(label: str, default: Optional[int] = None) -> Optional[int]:
    while True:
        raw = input(f"{label}{f' [{default}]' if default is not None else ''}: ").strip()
        if not raw:
            return default
        try:
            return int(raw)
        except ValueError:
            print("  Please enter a valid integer.")


def collect_one() -> dict:
    """Prompt for one measurement and return it as a dict."""
    client_id = prompt_text("Client / student ID", "")
    location_name = prompt_text("Current location (e.g. Lab 1, Seminar Hall)", "")
    ap_name = prompt_text("Current AP name (if known)", "")

    print("\n  Task type:")
    for tid, tname in TASKS:
        print(f"    {tid}. {tname}")
    task_type_id = prompt_int("  Task type ID", 2) or 2

    print("\n  Measurements:")
    speed_mbps = prompt_float("  Speed (Mbps)", 20.0) or 20.0
    latency_ms = prompt_float("  Latency (ms)", 60.0) or 60.0
    jitter_ms = prompt_float("  Jitter (ms)", 10.0) or 10.0
    packet_loss_pct = prompt_float("  Packet loss (%)", 0.2) or 0.2
    signal_dbm = prompt_float("  Signal strength (dBm)", -65.0) or -65.0
    signal_quality = prompt_float("  Signal quality (0-100)", 70.0) or 70.0

    client_latitude = prompt_float("  GPS latitude (optional)", None)
    client_longitude = prompt_float("  GPS longitude (optional)", None)
    gps_accuracy_m = prompt_float("  GPS accuracy m (optional)", None)

    return {
        "client_id": client_id or None,
        "location_name": location_name or None,
        "ap_name": ap_name or None,
        "task_type_id": task_type_id,
        "speed_mbps": speed_mbps,
        "latency_ms": latency_ms,
        "jitter_ms": jitter_ms,
        "packet_loss_pct": packet_loss_pct,
        "signal_dbm": signal_dbm,
        "signal_quality": signal_quality,
        "client_latitude": client_latitude,
        "client_longitude": client_longitude,
        "gps_accuracy_m": gps_accuracy_m,
        "collected_at": now_iso(),
    }


def main():
    print("\nWiFi Client Measurement Collector")
    print("---------------------------------")
    print(f"Saving to: {OUT_FILE}")

    # how many already collected (so the user sees the running total)
    existing = 0
    if OUT_FILE.exists():
        with OUT_FILE.open("r", encoding="utf-8") as f:
            existing = sum(1 for line in f if line.strip())
    print(f"Measurements already in file: {existing}\n")

    count = 0
    while True:
        print(f"--- New measurement (#{existing + count + 1}) ---")
        record = collect_one()
        with OUT_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        count += 1
        print(f"\n  Saved. Total this session: {count} (file total: {existing + count})\n")

        again = prompt_text("Record another? (y/n)", "y").lower()
        if not again.startswith("y"):
            break

    print(f"\nDone. {count} measurement(s) saved this session to:\n  {OUT_FILE}")
    print("Import them into MongoDB later with:  python db/import_measurements.py")


if __name__ == "__main__":
    main()
