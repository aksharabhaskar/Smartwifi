-- ============================================================
--  Fill latitude/longitude on the `location` table.
--  Matched by distinctive room token (robust to exact naming).
--  Run:  Get-Content db/update_location_gps.sql | docker exec -i smartwifi-mysql mysql -uroot -psmartwifi123 smartwifi
-- ============================================================
USE smartwifi;

UPDATE location SET latitude=12.922786, longitude=77.500878 WHERE location_name LIKE '%109%';                                 -- Near ISE109
UPDATE location SET latitude=12.922988, longitude=77.501066 WHERE location_name LIKE '%110%';                                 -- ISE110
UPDATE location SET latitude=12.923189, longitude=77.501056 WHERE location_name LIKE '%224%';                                 -- IS224
UPDATE location SET latitude=12.922786, longitude=77.500822 WHERE location_name LIKE '%304%';                                 -- IS304
UPDATE location SET latitude=12.922751, longitude=77.500897 WHERE location_name LIKE '%301%';                                 -- IS301 (from is302)
UPDATE location SET latitude=12.922758, longitude=77.500903 WHERE location_name LIKE '%303%';                                 -- IS303 (is302 nudged)
UPDATE location SET latitude=12.922890, longitude=77.501000 WHERE location_name LIKE '%112%';                                 -- ISE112C
UPDATE location SET latitude=12.923103, longitude=77.501013 WHERE location_name LIKE '%ISE%HOD%';                             -- Opp ISE HOD
UPDATE location SET latitude=12.923024, longitude=77.500946 WHERE location_name LIKE '%ASE%HOD%';                             -- Opp ASE HOD
UPDATE location SET latitude=12.922808, longitude=77.500892 WHERE location_name LIKE '%R&D%';                                 -- R&D Lab
UPDATE location SET latitude=12.923009, longitude=77.501017 WHERE location_name LIKE '%SEMINAR%';                             -- Seminar Hall
UPDATE location SET latitude=12.922892, longitude=77.501009 WHERE location_name LIKE '%006%';                                 -- AS006
UPDATE location SET latitude=12.923087, longitude=77.501082 WHERE location_name LIKE '%001%';                                 -- CR AS001  (AS lab)
UPDATE location SET latitude=12.923087, longitude=77.501082 WHERE location_name LIKE '%012%';                                 -- ASL012    (AS lab, same)

-- Labs (exclude CAD so plain labs don't catch CAD rows)
UPDATE location SET latitude=12.923128, longitude=77.501008 WHERE location_name LIKE '%LAB%1%' AND location_name NOT LIKE '%CAD%';  -- Lab 1
UPDATE location SET latitude=12.922989, longitude=77.500992 WHERE location_name LIKE '%LAB%2%' AND location_name NOT LIKE '%CAD%';  -- Lab 2
UPDATE location SET latitude=12.922821, longitude=77.501008 WHERE location_name LIKE '%LAB%4%' AND location_name NOT LIKE '%CAD%';  -- Lab 4

-- CAD labs
UPDATE location SET latitude=12.923203, longitude=77.500992 WHERE location_name LIKE '%CAD%1%';                               -- CAD Lab 1
UPDATE location SET latitude=12.923210, longitude=77.500985 WHERE location_name LIKE '%CAD%2%';                               -- CAD Lab 2 (nudged)

-- SF-12  (gets ASL001's coords). Match "12" but not 112 / 012.
UPDATE location SET latitude=12.922989, longitude=77.500999
  WHERE location_name LIKE '%12%' AND location_name NOT LIKE '%112%' AND location_name NOT LIKE '%012%';

-- ASL011 / ASL014 : near ASL012 (12.923087, 77.501082) but slightly offset so none overlap
UPDATE location SET latitude=12.923072, longitude=77.501094 WHERE location_name LIKE '%011%';   -- ASL011
UPDATE location SET latitude=12.923101, longitude=77.501068 WHERE location_name LIKE '%014%';   -- ASL014

-- ---- verify: see what got coords and what is still NULL ----
SELECT location_id, location_name, latitude, longitude FROM location ORDER BY location_id;
SELECT COUNT(*) AS still_null FROM location WHERE latitude IS NULL;
