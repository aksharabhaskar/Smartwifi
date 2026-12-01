-- Insert varied events across different real locations
-- Some under capacity (30), some over

INSERT INTO event (event_name, event_type, location_id, start_time, end_time, expected_attendance)
VALUES
  ('AI Workshop', 'Workshop', (SELECT location_id FROM location WHERE location_name = 'Lab 1'), '2026-10-22 14:00:00', '2026-10-22 16:00:00', 28),
  ('Database Seminar', 'Seminar', (SELECT location_id FROM location WHERE location_name = 'Seminar Hall'), '2026-10-23 10:00:00', '2026-10-23 12:00:00', 65),
  ('Python Coding Session', 'Workshop', (SELECT location_id FROM location WHERE location_name = 'CAD Lab 1'), '2026-10-24 15:00:00', '2026-10-24 17:00:00', 22),
  ('Placement Drive', 'Interview', (SELECT location_id FROM location WHERE location_name = 'Classroom AS001'), '2026-10-25 09:00:00', '2026-10-25 17:00:00', 18),
  ('Project Presentations', 'Seminar', (SELECT location_id FROM location WHERE location_name = 'Lab 2'), '2026-10-26 11:00:00', '2026-10-26 13:00:00', 35),
  ('Guest Lecture: ML', 'Lecture', (SELECT location_id FROM location WHERE location_name = 'Seminar Hall'), '2026-10-27 14:00:00', '2026-10-27 16:00:00', 72),
  ('Hackathon Kickoff', 'Workshop', (SELECT location_id FROM location WHERE location_name = 'R&D Lab'), '2026-10-28 10:00:00', '2026-10-28 12:00:00', 26);
