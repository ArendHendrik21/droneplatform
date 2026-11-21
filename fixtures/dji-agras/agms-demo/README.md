# Real DJI Agras Management Platform (AGMS) KML exports

Three files from the "Demo DJI Flight Logs" set (AcreConnect's public demo
data, 19 flights on 1 October 2025, Iowa, USA), kept with their original
file names - DJI puts the flight timestamp and record id in the name
(docs/research/dji-agras-bronformaten.md §2.1). Regression fixtures for the
DJI parser (ARCHITECTURE.md §2.7: real demo files are regression fixtures).

What they show, and what the parser relies on:

- `<kml>` without the OGC namespace, and no "DJI" text anywhere in the file.
- ExtendedData keys with spaces: `Aircraft Name`, `Flight Controller ID`,
  `Pilot Name`, `Flight Time` (ms), `Mode Selection`, `Height`,
  `Route Spacing` (m), `Task Flight Speed` (m/s), `Task Area` (unit depends on
  the account locale - acres here), `Spray amount` (mL).
- One LineString per flight, no timestamps per point, no field boundary.

The pilot name is part of the public demo data; it is not a customer.
