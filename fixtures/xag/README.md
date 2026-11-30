# Real XAG KML export

`xag_demo_export.kml`: one XAG field job ("land name" PennyDayHP1,
2 September 2025, Wyoming, USA) - 32 sorties aggregated into one Placemark
with the work route, plus a second Placemark with the field boundary
polygon. Regression fixture for the XAG parser.

Fields (lower case, units in brackets): `aircraft name` (registration-like
nickname), `serial number`, `user name` (masked phone number), `work time`
(local wall clock, no time zone), `work duration` (s), `work model`,
`work height` (m), `spray width` (m), `speed` (m/s), `work area` (m²),
`dosage` (mL/m²), `total dosage` (mL), `land name`, `flight number`.
