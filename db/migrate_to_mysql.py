#!/usr/bin/env python3
"""
Copy all relational tables from the SQLite DB into MySQL.
client_measurement is skipped on purpose (it goes to MongoDB).

Prereqs:
    pip install pymysql
    mysql -u root -p < schema_mysql.sql      # create the schema first

Edit MYSQL below for your credentials, then:
    python migrate_to_mysql.py
"""
import sqlite3
import pymysql
from pathlib import Path

SQLITE_PATH = Path(__file__).resolve().parent.parent / "wifi_project.db"

MYSQL = dict(host="localhost", user="root", password="smartwifi123",
             database="smartwifi", charset="utf8mb4")

# table -> columns, in dependency order (parents before children)
TABLES = {
    "location":          ["location_id","location_name","floor","latitude","longitude","description"],
    "status_lookup":     ["status_id","status_name"],
    "task_profile":      ["task_type_id","task_name","speed_weight","latency_weight",
                          "packet_loss_weight","jitter_weight","signal_weight","description"],
    "threshold_profile": ["threshold_id","profile_name","ap_model","max_connected_users",
                          "max_bandwidth_utilization_pct","max_airtime_utilization_pct",
                          "max_channel_utilization_pct","max_latency_ms","max_packet_loss_pct",
                          "min_signal_dbm","notes"],
    "access_point":      ["ap_id","ap_name","bssid","ip_address","ap_type","serial_number",
                          "controller_name","group_name","folder_name","firmware_version",
                          "location_id","threshold_id"],
    "ap_status_snapshot":["snapshot_id","ap_id","recorded_at","status_id","clients",
                          "usage_mbps","load_level","congestion_flag"],
    "event":             ["event_id","event_name","event_type","location_id","start_time",
                          "end_time","expected_attendance","notes"],
    "congestion_incident":["incident_id","source_type","source_ref_id","ap_name","location_id",
                          "start_time","end_time","trigger_metric","peak_value","severity",
                          "resolved_flag","notes"],
}


def main():
    s = sqlite3.connect(SQLITE_PATH); s.row_factory = sqlite3.Row
    m = pymysql.connect(**MYSQL); cur = m.cursor()
    cur.execute("SET FOREIGN_KEY_CHECKS = 0")

    for table, cols in TABLES.items():
        rows = s.execute(f"SELECT {','.join(cols)} FROM {table}").fetchall()
        if not rows:
            print(f"{table}: 0 rows"); continue
        cur.execute(f"DELETE FROM {table}")
        placeholders = ",".join(["%s"] * len(cols))
        data = [tuple(r[c] for c in cols) for r in rows]
        cur.executemany(
            f"INSERT INTO {table} ({','.join(cols)}) VALUES ({placeholders})", data)
        print(f"{table}: {len(data)} rows migrated")

    cur.execute("SET FOREIGN_KEY_CHECKS = 1")
    m.commit(); m.close(); s.close()
    print("Done.")


if __name__ == "__main__":
    main()
