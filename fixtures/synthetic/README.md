# Synthetic fixtures

`illustratief_perceel_dronten.geojson` is a hand-drawn, roughly 15 ha
quadrilateral near Dronten, used as the default parcel by
`backend/scripts/generate_synthetic_flights.py` and the Dutch demo job in
`backend/scripts/seed_demo_data.py`. It is **not** BRP data and may overlap
real parcels, ditches or roads. For real parcel boundaries, use the
script's `brp` command (BRP Gewaspercelen, RVO via PDOK, public domain).

Flight files generated over it are marked synthetic in three ways: an XML
comment at the top, "SYNTH" in the aircraft name and serial, and the pilot
name "Synthetische piloot".
