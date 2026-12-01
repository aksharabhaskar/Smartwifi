#!/bin/bash

BASE_URL="http://localhost:5000"

echo "========================================="
echo "Testing SMART-WiFi Backend API"
echo "========================================="
echo

# Student Endpoints
echo "=== 1. GET /api/student/overview ==="
curl -s "$BASE_URL/api/student/overview" | head -c 200
echo -e "\n"

echo "=== 2. GET /api/student/best-location ==="
curl -s "$BASE_URL/api/student/best-location?floor=First%20Floor" | head -c 200
echo -e "\n"

echo "=== 3. POST /api/student/measurement ==="
MEASUREMENT_RESPONSE=$(curl -s -X POST "$BASE_URL/api/student/measurement" \
  -H "Content-Type: application/json" \
  -d '{
    "client_id": "TEST-001",
    "ap_name": "ISE-AE-GF-AP04-NEAR ISE109",
    "location_name": "NEAR ISE109",
    "task_type_id": 1,
    "speed_mbps": 45.5,
    "latency_ms": 12,
    "jitter_ms": 2,
    "packet_loss_pct": 0.1,
    "signal_dbm": -55,
    "signal_quality": 85
  }')
echo "$MEASUREMENT_RESPONSE"
MEASUREMENT_ID=$(echo "$MEASUREMENT_RESPONSE" | grep -o '"measurement_id":[0-9]*' | grep -o '[0-9]*')
echo

echo "=== 4. GET /api/student/worth-staying (measurement_id=$MEASUREMENT_ID) ==="
curl -s "$BASE_URL/api/student/worth-staying?measurement_id=$MEASUREMENT_ID" | head -c 300
echo -e "\n"

echo "=== 5. GET /api/student/ap-health ==="
curl -s "$BASE_URL/api/student/ap-health" | head -c 200
echo -e "\n"

# Admin Endpoints
echo "=== 6. GET /api/admin/overview ==="
curl -s "$BASE_URL/api/admin/overview" | head -c 200
echo -e "\n"

echo "=== 7. GET /api/admin/most-overloaded ==="
curl -s "$BASE_URL/api/admin/most-overloaded?limit=5" | head -c 200
echo -e "\n"

echo "=== 8. GET /api/admin/congestion-history ==="
curl -s "$BASE_URL/api/admin/congestion-history" | head -c 200
echo -e "\n"

echo "=== 9. GET /api/admin/capacity-planning ==="
curl -s "$BASE_URL/api/admin/capacity-planning" | head -c 200
echo -e "\n"

echo "=== 10. GET /api/admin/whatif ==="
curl -s "$BASE_URL/api/admin/whatif?location_name=SEMINARHALL&hour=14&expected=50"
echo -e "\n"

echo "=== 11. GET /api/admin/threshold ==="
THRESHOLD_RESPONSE=$(curl -s "$BASE_URL/api/admin/threshold")
echo "$THRESHOLD_RESPONSE"
echo

echo "=== 12. PUT /api/admin/threshold ==="
curl -s -X PUT "$BASE_URL/api/admin/threshold" \
  -H "Content-Type: application/json" \
  -d '{"max_connected_users": 35}'
echo -e "\n"

echo "=== 13. GET /api/admin/threshold (after update) ==="
curl -s "$BASE_URL/api/admin/threshold"
echo -e "\n"

echo "=== 14. POST /api/admin/event ==="
curl -s -X POST "$BASE_URL/api/admin/event" \
  -H "Content-Type: application/json" \
  -d '{
    "event_name": "API Test Event",
    "event_type": "seminar",
    "location_name": "SEMINARHALL",
    "start_time": "2026-10-21 14:00:00",
    "end_time": "2026-10-21 16:00:00",
    "expected_attendance": 60
  }'
echo -e "\n"

echo "========================================="
echo "All API tests completed!"
echo "========================================="
