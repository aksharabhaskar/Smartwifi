-- SMART-WiFi: floor-plan coordinate corrections
-- Rebuilt from the real building layout so the map + recommender read true.
-- Run:  Get-Content fix_coords.sql | docker exec -i smartwifi-mysql mysql -uroot -psmartwifi123 smartwifi

-- ISE first floor (main corridor)
UPDATE location SET latitude=12.92304,  longitude=77.50090  WHERE location_name='Room IS224';
UPDATE location SET latitude=12.92304,  longitude=77.500937 WHERE location_name='Near ISE HOD';
UPDATE location SET latitude=12.92304,  longitude=77.501011 WHERE location_name='Seminar Hall';
UPDATE location SET latitude=12.92296,  longitude=77.501011 WHERE location_name='Lab 1';
UPDATE location SET latitude=12.92296,  longitude=77.501084 WHERE location_name='Lab 2';
UPDATE location SET latitude=12.92304,  longitude=77.501121 WHERE location_name='Lab 4';
UPDATE location SET latitude=12.92296,  longitude=77.501269 WHERE location_name='R&D Lab';

-- IS30 classrooms (one floor up, east end) + Second Floor AP-12 with them
UPDATE location SET latitude=12.923108, longitude=77.501177 WHERE location_name='Second Floor AP-12';
UPDATE location SET latitude=12.923108, longitude=77.501213 WHERE location_name='Room IS301';
UPDATE location SET latitude=12.923108, longitude=77.50125  WHERE location_name='Room IS303';
UPDATE location SET latitude=12.923108, longitude=77.501287 WHERE location_name='Room IS304';

-- AS labs (one floor below Lab 1 / Lab 2)
UPDATE location SET latitude=12.922883, longitude=77.500992 WHERE location_name='Lab ASL011';
UPDATE location SET latitude=12.922883, longitude=77.501029 WHERE location_name='Lab ASL012';
UPDATE location SET latitude=12.922883, longitude=77.501066 WHERE location_name='Lab ASL014';

-- Aerospace wing (opposite the AS labs)
UPDATE location SET latitude=12.922811, longitude=77.500992 WHERE location_name='Classroom AS001';
UPDATE location SET latitude=12.922811, longitude=77.501029 WHERE location_name='Near AS006';
UPDATE location SET latitude=12.922811, longitude=77.500955 WHERE location_name='Near ASE HOD';
UPDATE location SET latitude=12.922748, longitude=77.500937 WHERE location_name='CAD Lab 1';
UPDATE location SET latitude=12.922748, longitude=77.500974 WHERE location_name='CAD Lab 2';

-- Lower-ground ISE rooms
UPDATE location SET latitude=12.922928, longitude=77.500771 WHERE location_name='Near ISE109';
UPDATE location SET latitude=12.922928, longitude=77.500808 WHERE location_name='Room ISE110';
UPDATE location SET latitude=12.922928, longitude=77.500863 WHERE location_name='Near ISE112C';

-- verify: every row still has coordinates
SELECT COUNT(*) AS total, SUM(latitude IS NULL OR longitude IS NULL) AS still_null FROM location;
