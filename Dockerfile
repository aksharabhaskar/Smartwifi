# SMART-WiFi container for Cloud Run (or any container host).
# Build from the PROJECT ROOT (where app/ lives):  docker build -t smartwifi .
FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Cloud Run injects PORT (defaults to 8080). app.py lives in app/backend and
# imports db.py from the same folder, and serves ../frontend — so run gunicorn
# from that directory for both `app:app` and the frontend path to resolve.
ENV PORT=8080
CMD exec gunicorn --chdir app/backend --bind :$PORT --workers 2 --threads 4 --timeout 120 app:app
