#!/usr/bin/env python3
"""
Set up the MongoDB side: the `client_measurement` collection.

Why Mongo for this one: a measurement is a self-contained, append-only document
with optional/nested fields (GPS may be absent, metrics are grouped). That shape
fits a document store; the rest of the data (fixed schema + joins) stays in MySQL.

Prereqs:
    pip install pymongo
    # MongoDB running locally (mongod) OR a free MongoDB Atlas cluster.

Run:
    python setup_mongodb.py          # creates indexes, shows the document shape
"""
from pymongo import MongoClient, ASCENDING
from datetime import datetime

MONGO_URI = "mongodb://localhost:27017"   # or your Atlas connection string
DB_NAME = "smartwifi"


def main():
    client = MongoClient(MONGO_URI)
    db = client[DB_NAME]
    col = db["client_measurement"]

    # indexes: query by location/time and by breach flag
    col.create_index([("location_name", ASCENDING)])
    col.create_index([("timestamp", ASCENDING)])
    col.create_index([("breached", ASCENDING)])

    # the document shape (one measurement = one document)
    example = {
        "client_id": "web-1730000000000",
        "ap_name": "ISE-AE-FF-AP9-SEMINARHALL",
        "location_name": "Seminar Hall",
        "task_type_id": 4,
        "metrics": {
            "speed_mbps": 25.5,
            "latency_ms": 55.0,
            "jitter_ms": 10.0,
            "packet_loss_pct": 0.3,
            "signal_dbm": -60.0,
            "signal_quality": 75.0
        },
        "gps": {"lat": None, "lon": None, "accuracy_m": None},   # optional block
        "timestamp": datetime.utcnow(),
        "breached": False,          # set when scored against the MySQL threshold
        "trigger_metric": None,
        "severity": None
    }
    print("client_measurement document shape:")
    import json
    print(json.dumps({**example, "timestamp": "2026-10-21T09:00:00"}, indent=2))
    print(f"\nCollection ready in db '{DB_NAME}'. Current count:", col.count_documents({}))
    client.close()


if __name__ == "__main__":
    main()
