-- ============================================================
--  SMART-WiFi  —  MySQL schema (relational core)
--  client_measurement is NOT here: it lives in MongoDB.
--  Run:  mysql -u root -p < schema_mysql.sql
-- ============================================================
CREATE DATABASE IF NOT EXISTS smartwifi
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE smartwifi;

-- drop in FK-safe order for a clean re-run
SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS congestion_incident;
DROP TABLE IF EXISTS event;
DROP TABLE IF EXISTS ap_status_snapshot;
DROP TABLE IF EXISTS access_point;
DROP TABLE IF EXISTS threshold_profile;
DROP TABLE IF EXISTS task_profile;
DROP TABLE IF EXISTS status_lookup;
DROP TABLE IF EXISTS location;
SET FOREIGN_KEY_CHECKS = 1;

CREATE TABLE location (
    location_id   INT AUTO_INCREMENT PRIMARY KEY,
    location_name VARCHAR(120) NOT NULL UNIQUE,
    floor         VARCHAR(60),
    latitude      DOUBLE,
    longitude     DOUBLE,
    description    TEXT
);

CREATE TABLE status_lookup (
    status_id   INT PRIMARY KEY,
    status_name VARCHAR(40) NOT NULL
);

CREATE TABLE task_profile (
    task_type_id       INT PRIMARY KEY,
    task_name          VARCHAR(80) NOT NULL UNIQUE,
    speed_weight       DOUBLE NOT NULL,
    latency_weight     DOUBLE NOT NULL,
    packet_loss_weight DOUBLE NOT NULL,
    jitter_weight      DOUBLE NOT NULL,
    signal_weight      DOUBLE NOT NULL,
    description        TEXT
);

CREATE TABLE threshold_profile (
    threshold_id                   INT PRIMARY KEY,
    profile_name                   VARCHAR(120) NOT NULL,
    ap_model                       VARCHAR(80)  NOT NULL,
    max_connected_users            INT    NOT NULL,
    max_bandwidth_utilization_pct  DOUBLE NOT NULL,
    max_airtime_utilization_pct    DOUBLE NOT NULL,
    max_channel_utilization_pct    DOUBLE NOT NULL,
    max_latency_ms                 DOUBLE NOT NULL,
    max_packet_loss_pct            DOUBLE NOT NULL,
    min_signal_dbm                 DOUBLE NOT NULL,
    notes                          TEXT
);

CREATE TABLE access_point (
    ap_id            INT AUTO_INCREMENT PRIMARY KEY,
    ap_name          VARCHAR(120) NOT NULL UNIQUE,
    bssid            VARCHAR(40),
    ip_address       VARCHAR(40),
    ap_type          VARCHAR(60),
    serial_number    VARCHAR(60),
    controller_name  VARCHAR(80),
    group_name       VARCHAR(80),
    folder_name      VARCHAR(80),
    firmware_version VARCHAR(80),
    location_id      INT,
    threshold_id     INT,
    FOREIGN KEY (location_id)  REFERENCES location(location_id),
    FOREIGN KEY (threshold_id) REFERENCES threshold_profile(threshold_id)
);

CREATE TABLE ap_status_snapshot (
    snapshot_id     INT AUTO_INCREMENT PRIMARY KEY,
    ap_id           INT NOT NULL,
    recorded_at     DATETIME NOT NULL,
    status_id       INT,
    clients         INT,
    usage_mbps      DOUBLE,
    load_level      VARCHAR(20),
    congestion_flag TINYINT,
    FOREIGN KEY (ap_id)     REFERENCES access_point(ap_id),
    FOREIGN KEY (status_id) REFERENCES status_lookup(status_id),
    UNIQUE KEY ux_snapshot_ap_time (ap_id, recorded_at),
    INDEX ix_snapshot_recorded (recorded_at),
    INDEX ix_snapshot_ap (ap_id)
);

CREATE TABLE event (
    event_id            INT AUTO_INCREMENT PRIMARY KEY,
    event_name          VARCHAR(160) NOT NULL,
    event_type          VARCHAR(80)  NOT NULL,
    location_id         INT NOT NULL,
    start_time          DATETIME,
    end_time            DATETIME,
    expected_attendance INT,
    notes               TEXT,
    FOREIGN KEY (location_id) REFERENCES location(location_id)
);

-- incidents generated from client measurements (which live in Mongo);
-- source_ref_id stores the Mongo measurement's id as text.
CREATE TABLE congestion_incident (
    incident_id    INT AUTO_INCREMENT PRIMARY KEY,
    source_type    VARCHAR(30) NOT NULL,
    source_ref_id  VARCHAR(64),
    ap_name        VARCHAR(120),
    location_id    INT,
    start_time     DATETIME NOT NULL,
    end_time       DATETIME,
    trigger_metric VARCHAR(40) NOT NULL,
    peak_value     DOUBLE NOT NULL,
    severity       VARCHAR(20) NOT NULL,
    resolved_flag  TINYINT NOT NULL DEFAULT 0,
    notes          TEXT,
    FOREIGN KEY (location_id) REFERENCES location(location_id)
);
