# SMART-WiFi

A campus WiFi congestion monitor, room recommender, and event scheduler — one
dashboard that serves both students and network admins. Built around a
**polyglot (dual-database)** persistence model: MySQL for the stable
relational core, MongoDB for high-volume, variable-shape client measurements.

> Live demo (Google Cloud Run):
> https://smartwifi-153182819314.asia-south1.run.app/app#admin

---

## 1. What the system does

### For students
- **Live speed test in the browser.** The page measures *latency*, *jitter*
  and *download throughput* by hitting two backend endpoints (`/api/ping`
  and `/api/speedtest-payload`). No native app, no plugin.
- **Verdict per task.** The measurement is scored against five task profiles
  (video call, lecture stream, assignment upload, etc.) — each weights the
  three metrics differently — and returns *"Good here / Usable / Move
  elsewhere"* per task.
- **"Is this spot busier than usual?"** Compares the student's current
  location against its typical load for that hour of day.
- **Nearest-room recommender.** When a room is weak, the app names a better
  room nearby — ranked by haversine distance and live health reports from
  other students, with historical usual-load as a fallback.

### For admins
- **Four KPIs:** clients online, APs healthy / total, open incidents,
  average network health.
- **Topology map** of every AP with a 0–100 network score and a
  "consistently busy" flag.
- **Timeseries chart** of clients over time against fleet capacity.
- **Incident feed** — breached client measurements, re-evaluated live
  against the current threshold.
- **What-if planner** — given a location, hour and expected attendance,
  classify the risk as Low / Medium / High.
- **Event scheduler** — split an event's attendees across free rooms,
  packed by capacity and ranked by how well each room suits the event's
  task type. High-priority events (online assessment, quiz) take the
  best-wifi rooms first; a Hackathon deliberately takes weaker rooms so
  the good ones are conserved for critical events. Double-booking is
  rejected server-side.
- **Threshold tuning.** Change the minimum health score and the incident
  count re-computes live.

---

## 2. Architecture at a glance

```
          ┌────────────────────────────┐
          │  Browser (vanilla JS/HTML) │
          │  landing + app (two pages) │
          └──────────────┬─────────────┘
                         │  HTTPS (JSON)
                         ▼
          ┌────────────────────────────┐
          │  Flask backend (Python)    │
          │  app/backend/app.py        │  ← REST endpoints
          │  app/backend/db.py         │  ← data layer
          └───────┬────────────┬───────┘
                  │            │
         ┌────────▼───┐   ┌────▼──────────┐
         │   MySQL    │   │   MongoDB     │
         │ relational │   │  documents    │
         │  core      │   │ client_       │
         │ (rooms,    │   │ measurement   │
         │  APs,      │   │ (append-only) │
         │  events,   │   └───────────────┘
         │  thresh-   │
         │  olds,     │
         │  incidents)│
         └────────────┘
```

**Deployment:** Docker image → Google Cloud Run (`asia-south1`). In the
cloud, MySQL is Cloud SQL reached over a Unix socket
(`/cloudsql/<project>:<region>:<instance>`); locally it's TCP
(`localhost:3306`). MongoDB runs in a Docker container locally; in the
cloud it's a managed instance reachable via `MONGO_URI`.

---

## 3. Why two databases? (The polyglot persistence argument)

The data splits cleanly into two very different shapes:

| Concern | MySQL — right tool | MongoDB — right tool |
|---|---|---|
| **Shape** | Stable, schema-defined (rooms, APs, thresholds, events) | Evolving, nested (per-measurement metrics + GPS + context) |
| **Relationships** | Heavy — FKs between location → access_point → ap_status_snapshot, events → location, incidents → location | Essentially flat per document |
| **Query style** | Aggregations, joins, views (reporting) | Point writes, time-scan reads |
| **Write pattern** | Low rate, config-like | High rate, append-only |
| **Integrity** | ACID transactions matter (event double-booking check) | Not needed per-measurement |

The one place the two databases **cross** is the breach pipeline:

> `save_measurement()` → **insert doc in MongoDB** → score it against the
> MySQL `threshold_profile` → if breached, **insert a row in MySQL
> `congestion_incident`** with `source_ref_id = <Mongo _id>`.

This gives us an auditable foreign key from a relational incident back to
its exact source document.

---

## 4. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Backend | **Flask 3** + **Flask-CORS** | Minimal, explicit routing; plays well with Cloud Run |
| App server | **gunicorn** (2 workers × 4 threads) | Production WSGI server inside the container |
| Relational DB driver | **PyMySQL** with `DictCursor` + **parameterised queries** | Pure Python (no C deps on Alpine), protects against SQLi |
| Document DB driver | **pymongo** | First-party driver |
| Frontend | Vanilla HTML/CSS/JS, Chart.js for the timeseries | Zero build step — ships as static files served by Flask |
| Container | **Python 3.11-slim** | Small image for Cloud Run cold-start |
| Hosting | **Google Cloud Run** + **Cloud SQL** | Auto-scaling, pay-per-request, managed MySQL |

---

## 5. Database schema (MySQL)

All tables live in the `smartwifi` database. Full DDL: `db/schema_mysql.sql`.

| Table | Purpose |
|---|---|
| `location` | Rooms / labs / halls. One row per physical space. Has lat/lon. |
| `status_lookup` | Lookup table for AP status (Online, Offline, Degraded…). |
| `task_profile` | Five task types (video call, upload, lecture stream, …) with per-metric weights that sum to the task's quality score. |
| `threshold_profile` | A single-row (per profile) table holding capacity + the `min_health_score` cutoff used for breach decisions. |
| `access_point` | One AP per room. FKs to `location` and `threshold_profile`. |
| `ap_status_snapshot` | Historical AP telemetry (clients, usage, status at a timestamp). Powers the "usual load by hour" view. |
| `event` | Scheduled events bound to a location + time window + expected attendance. Used by the event planner and the double-booking check. |
| `congestion_incident` | One row per breached measurement. `source_type='measurement'` and `source_ref_id` carries the Mongo `_id` of the originating document. |

### Views (reporting layer)
Reports read from views, not raw tables — logic stays in SQL, Python stays
thin:

- `v_usual_load_by_hour` — avg clients per location per hour of day.
- `v_ap_map` — AP + location + lat/lon + descriptive load for the map.
- `v_student_view` — per-location state for the student overview.
- `v_usually_congested` — hours when rooms are typically busy.
- `v_admin_view` — admin-facing composite.

### MongoDB collection
`smartwifi.client_measurement` — append-only documents, one per speed test:

```json
{
  "_id": ObjectId("..."),
  "client_id": "stu_17",
  "student_id": "stu_17",
  "ap_name": "AP-LAB1",
  "location_name": "Lab 1",
  "task_type_id": 2,
  "metrics": { "latency_ms": 180, "jitter_ms": 24, "speed_mbps": 12 },
  "gps": { "lat": 12.97, "lon": 77.59, "accuracy_m": 8 },
  "timestamp": ISODate("..."),
  "breached": true,
  "trigger_metric": "latency",
  "severity": "High",
  "health_score": 34.2
}
```

---

## 6. The health scoring model

Three browser-measurable metrics are normalised to 0..1 and blended:

| Metric | Perfect (score = 1) | Zero (score = 0) | Default weight |
|---|---|---|---|
| Download speed | 100 Mbps | 0 Mbps | 0.30 |
| Latency | 0 ms | 200 ms | 0.50 |
| Jitter | 0 ms | 50 ms | 0.20 |

**Composite health =** `100 × Σ (component × weight)` → a single 0–100
score (`app/backend/db.py :: health_score`).

**Breach decision:** if `health < threshold_profile.min_health_score`, the
measurement is a breach. The *trigger metric* is whichever component
dragged the score down the most. Severity is `Critical` when health is
below half the cutoff, otherwise `High`.

**Task fitness** (the "worth staying" verdict): the same three normalised
components re-weighted by the task's own `speed_weight / latency_weight /
jitter_weight` from `task_profile`. ≥ 70 → *Good here*; ≥ 55 → *Usable*;
below → *Move elsewhere*.

---

## 7. REST API (surface)

Base URL (local): `http://localhost:5000` · all JSON. Full contract in
[`docs/api_contract.md`](docs/api_contract.md).

### Student
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/student/overview` | Usual per-location state (opt. `?floor=`) |
| GET | `/api/student/best-location` | Quietest rooms at current hour |
| GET | `/api/ping` | 204 — used to time latency + jitter |
| GET | `/api/speedtest-payload?bytes=N` | Fixed-size blob for throughput |
| POST | `/api/student/measurement` | Record a speed test — writes to Mongo, may log an incident |
| GET | `/api/student/worth-staying?measurement_id=` | Per-task verdict |
| GET | `/api/student/busier-than-usual?measurement_id=` | Compare to usual load |
| GET | `/api/student/ap-map` | AP map for the student view |
| GET | `/api/student/nearby-aps?location_name=` | Nearest-room recommender |
| GET | `/api/student/tasks` | Task profiles (for the chip selector) |

### Admin
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/admin/ap-map` | Full AP map with network scores |
| GET | `/api/admin/kpis` | Four-tile KPIs |
| GET | `/api/admin/timeseries` | Clients-over-time + capacity + health |
| GET | `/api/admin/incidents` | Breached client measurements (opt. `location_name`, `severity`) |
| GET | `/api/admin/consistently-busy` | Rooms whose avg clients ≥ 70% of capacity |
| GET | `/api/admin/whatif` | Risk label for a location/hour/expected count |
| GET | `/api/admin/event-types` | Priorities & copy for the planner UI |
| GET | `/api/admin/allocate` | Dry-run: how an event would split across rooms |
| POST | `/api/admin/schedule-event` | Commit the plan (one `event` row per room) |
| GET/PUT | `/api/admin/threshold` | Read / update `min_health_score`, with live breach recount |
| GET | `/api/admin/events` | List scheduled events (opt. `location_name`) |
| POST | `/api/admin/event` | Create a single event (rejects overlapping bookings) |

---

## 8. Repository layout

```
smartwifi/
├── app/
│   ├── backend/
│   │   ├── app.py          # Flask routes
│   │   └── db.py           # Data layer: MySQL + Mongo + scoring + planner
│   └── frontend/
│       ├── smartwifi_landing.html   # Marketing / landing page
│       └── smartwifi_teal.html      # The app itself (admin + student)
├── db/
│   ├── schema_mysql.sql    # DDL for all MySQL tables
│   ├── views_mysql.sql     # Reporting views
│   ├── features.sql        # Extra analytical SQL
│   ├── seed_demo_data.py   # Python seeder
│   ├── seed_real_events.sql
│   ├── seed_seminar_events.py
│   ├── setup_mongodb.py    # Create Mongo DB + indexes
│   ├── migrate_to_mysql.py # One-shot migration helper
│   ├── build_incidents.py  # Backfill congestion_incident
│   ├── wifi_congestion_monitor.py   # Offline analysis / recomputes
│   └── ...                 # Cleaners, GPS fixes, recompute scripts
├── data/
│   ├── access_point_table_seed.csv
│   ├── AP_status.csv
│   ├── task_profile_seed.csv
│   └── threshold_profile_seed.csv
├── client_measurements_seed.jsonl   # Seed documents for Mongo
├── docs/
│   └── api_contract.md     # Endpoint reference
├── component8_evidence/
│   └── snippets/           # Code-quality evidence (parameterised queries, etc.)
├── create_student_table.sql
├── fix_coords.sql          # One-off GPS corrections
├── wifi_project.db         # SQLite copy (for the "it just runs" demo)
├── Dockerfile              # Cloud Run / any container host
├── .dockerignore
├── .env.example            # Config template — copy to .env
├── .gitignore
├── requirements.txt
├── test_api.sh             # Smoke tests (bash + curl)
└── TEST_CHECKLIST.md       # Manual pre-demo checklist
```

---

## 9. Running it locally (Windows / PowerShell)

### Prerequisites
- Python 3.11+
- Docker Desktop (easiest way to get MySQL + MongoDB locally)

### 1. Clone and install
```powershell
git clone https://github.com/aksharabhaskar/Smartwifi.git
cd Smartwifi
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Set up environment
```powershell
Copy-Item .env.example .env
# Edit .env with your real MySQL password, etc.
```

Variables used by `app/backend/db.py`:

| Var | Default | Notes |
|---|---|---|
| `MYSQL_USER` | `root` | |
| `MYSQL_PASSWORD` | `smartwifi123` | **Change this in your `.env`.** |
| `MYSQL_DB` | `smartwifi` | |
| `MYSQL_HOST` | `localhost` | Ignored if `MYSQL_SOCKET` is set |
| `MYSQL_PORT` | `3306` | |
| `MYSQL_SOCKET` | *(unset)* | Set this on Cloud Run for Cloud SQL |
| `MONGO_URI` | `mongodb://localhost:27017` | |
| `MONGO_DB` | `smartwifi` | |

### 3. Bring up the databases (Docker)
```powershell
docker run -d --name smartwifi-mysql `
  -e MYSQL_ROOT_PASSWORD=smartwifi123 `
  -e MYSQL_DATABASE=smartwifi `
  -p 3306:3306 mysql:8

docker run -d --name smartwifi-mongo -p 27017:27017 mongo:7
```

### 4. Create the schema + views + seed
```powershell
# schema
Get-Content db/schema_mysql.sql | docker exec -i smartwifi-mysql mysql -uroot -psmartwifi123
# views
Get-Content db/views_mysql.sql  | docker exec -i smartwifi-mysql mysql -uroot -psmartwifi123 smartwifi
# seed MySQL
python db/seed_demo_data.py
# seed Mongo
python db/setup_mongodb.py
```

### 5. Run the app
```powershell
cd app\backend
python app.py
```
Open **http://localhost:5000** for the landing page or
**http://localhost:5000/app#admin** for the dashboard.

### 6. Smoke-test the API
```powershell
curl.exe http://localhost:5000/api/ping -I
curl.exe http://localhost:5000/api/admin/kpis
curl.exe "http://localhost:5000/api/student/best-location?floor=First%20Floor"
```

For the full pre-demo pass, work through
[`TEST_CHECKLIST.md`](TEST_CHECKLIST.md).

---

## 10. Running it in Docker / Cloud Run

Build and run the full image locally:
```powershell
docker build -t smartwifi .
docker run --rm -p 8080:8080 `
  -e MYSQL_HOST=host.docker.internal `
  -e MYSQL_PASSWORD=smartwifi123 `
  -e MONGO_URI=mongodb://host.docker.internal:27017 `
  smartwifi
```

For Cloud Run, build with Cloud Build and deploy against a Cloud SQL
instance; `MYSQL_SOCKET=/cloudsql/<project>:<region>:<instance>` replaces
`MYSQL_HOST` / `MYSQL_PORT`.

---

## 11. Talking points for the viva

If a professor asks *"why did you…"* — here are the honest answers,
grouped so you can walk through them.

### Design
- **Why Flask (not Django / FastAPI)?** The surface is small (~20
  endpoints, no auth, no ORM needed). Flask + raw SQL keeps the mapping
  from "idea" to "code" one line deep, which matters when the examiner
  asks to trace one endpoint end-to-end.
- **Why vanilla JS (no React)?** Zero build step → the container is just
  `python + static files`. Keeps Cloud Run cold-starts small and makes
  the demo reproducible on any machine with a browser.
- **Why views, not stored procedures?** Views compose well with Python's
  thin `sql(view, filters)` pattern; procedures would duplicate control
  flow that already lives in Python.

### Data model
- **Why dual-database?** See §3. The one sentence: *measurements are
  variable-shape and append-only (Mongo), everything else needs joins and
  constraints (MySQL)*.
- **Why one AP per room?** It matches the real deployment on campus and
  removes an ambiguous "which AP served this client" lookup from the
  critical path. `list_incidents` falls back to the room's AP when a seed
  measurement didn't record one.
- **Why `source_ref_id` on incidents?** Full auditability: every
  relational incident row points back to the exact Mongo document that
  caused it.

### Algorithms
- **Composite health score vs. per-metric thresholds.** The old model
  flagged a breach the moment any single metric crossed its own line
  (noisy and over-sensitive). The composite score lets one great metric
  partially rescue one weak one, which matches how students actually
  experience the network.
- **Event planner priorities.** Priority 1 events (online assessment)
  sort rooms best-wifi-first; priority ≥ 5 (Hackathon, Hands-on Lab)
  sort weakest-first, so the good rooms are *conserved* for exams and
  quizzes.
- **Nearest-room recommender.** Haversine for distance, live measurement
  ranking first, `v_usual_load_by_hour` as the fallback — so the feature
  still works on day one when no measurements exist yet.

### Security / robustness
- **Parameterised queries everywhere.** See `component8_evidence/snippets/
  01_parameterised_query.py` — no string interpolation touches SQL.
- **Capacity bounds on `/api/speedtest-payload`.** The size argument is
  clamped to 0.1–10 MB server-side so a client can't ask for a huge
  payload.
- **Event double-booking rejected server-side** (`busy_locations`), not
  just hidden client-side.
- **Env-based config.** Credentials come from the environment with
  local-dev fallbacks; `.env` is gitignored, `.env.example` ships the
  template.

### Deployment
- **Cloud Run + Cloud SQL.** Auto-scaling to zero (free when idle), no
  servers to patch, and the exact same Docker image runs locally.
- **Unix-socket switch.** `MYSQL_SOCKET` is the only variable that
  changes between dev and prod — host/port fallbacks handle the local
  case.

---

## 12. Known limitations (be honest with the examiner)

- **No authentication.** Any browser can hit admin endpoints. Fine for a
  coursework demo; would need OAuth / IAM before any production use.
- **Hard-coded dev password in `app/backend/db.py:29`.** The default
  `smartwifi123` is used only when `MYSQL_PASSWORD` is unset — rotate it
  for any non-demo deploy.
- **`count_breached` walks every Mongo document.** Fine at hundreds; would
  need an aggregation pipeline or a materialised breach collection at
  hundreds of thousands.
- **Hours clamped to 9..17.** The demo dataset only covers 9 AM – 5 PM
  (`current_hour()` in `app.py`), so panels never go empty.
- **One AP per room assumption** is wired into `list_incidents`'
  fallback lookup; a real multi-AP room would need an explicit
  `measurement.ap_name` on every record.

---

## 13. Credits

Built as the final-year database-systems project. The polyglot
persistence design, event-planner algorithm, and composite health model
are the project's own contributions; the Flask + PyMySQL + pymongo stack
is standard open-source.
