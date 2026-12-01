-- Clean location names to human-readable format
UPDATE location SET location_name = 'Near ISE109' WHERE location_name = 'NEAR ISE109';
UPDATE location SET location_name = 'Room ISE110' WHERE location_name = 'ISE110';
UPDATE location SET location_name = 'Room IS224' WHERE location_name = 'INSIDE IS224';
UPDATE location SET location_name = 'Lab 4' WHERE location_name = 'LAB4';
UPDATE location SET location_name = 'Seminar Hall' WHERE location_name = 'SEMINARHALL';
UPDATE location SET location_name = 'Lab 1' WHERE location_name = 'LAB1';
UPDATE location SET location_name = 'Near ISE112C' WHERE location_name = 'NEAR ISE112C';
UPDATE location SET location_name = 'Room IS304' WHERE location_name = 'IS304';
UPDATE location SET location_name = 'Near ISE HOD' WHERE location_name = 'OPP ISEHOD';
UPDATE location SET location_name = 'Lab ASL011' WHERE location_name = 'INSIDE ASL011';
UPDATE location SET location_name = 'R&D Lab' WHERE location_name = 'OPP R&DLAB';
UPDATE location SET location_name = 'Near ASE HOD' WHERE location_name = 'OPP ASE HOD';
UPDATE location SET location_name = 'Second Floor AP-12' WHERE location_name = '12';
UPDATE location SET location_name = 'Lab ASL014' WHERE location_name = 'INSIDE ASL014';
UPDATE location SET location_name = 'Classroom AS001' WHERE location_name = 'CR AS001';
UPDATE location SET location_name = 'Room IS301' WHERE location_name = 'IS301';
UPDATE location SET location_name = 'CAD Lab 2' WHERE location_name = 'CADLAB2';
UPDATE location SET location_name = 'CAD Lab 1' WHERE location_name = 'CADLAB1';
UPDATE location SET location_name = 'Lab 2' WHERE location_name = 'LAB2';
UPDATE location SET location_name = 'Room IS303' WHERE location_name = 'INSIDE SR IS303';
UPDATE location SET location_name = 'Near AS006' WHERE location_name = 'NEAR AS006';
UPDATE location SET location_name = 'Lab ASL012' WHERE location_name = 'ASL012';

-- Update denormalized columns in client_measurement
UPDATE client_measurement SET current_location_name =
  (SELECT location_name FROM location WHERE location.location_id = client_measurement.location_id)
  WHERE location_id IS NOT NULL;

-- Update denormalized columns in ap_status_snapshot (via JOIN through access_point)
-- (These don't have location_name denormalized, so no action needed)
