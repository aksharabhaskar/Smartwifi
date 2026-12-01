-- SMART-WiFi: student entity. student_id is a unique, consistent id the app
-- generates per client and reuses; it is the primary key, so each student is
-- stored exactly once. Client measurements (in MongoDB) carry this id.
-- Run:  Get-Content create_student_table.sql | docker exec -i smartwifi-mysql mysql -uroot -psmartwifi123 smartwifi

CREATE TABLE IF NOT EXISTS student (
  student_id  VARCHAR(40) PRIMARY KEY,
  created_at  DATETIME DEFAULT CURRENT_TIMESTAMP
);

SELECT COUNT(*) AS students FROM student;
