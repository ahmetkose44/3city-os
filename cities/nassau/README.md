# Nassau County, NY

Data connectors for the Nassau city package. Self-contained: nothing here depends on, or changes, the shared 3City OS
code. When the shared "city package" structure lands (PR 1), it registers `nassau_feeds.catalog.FEEDS`.

| Feed | Source | Refresh |
|---|---|---|
| `lirr` (trips, delays, train positions) | MTA GTFS-realtime | 30 s |
| `lirr-alerts`, `subway-alerts` | MTA | 60 s |
| `subway-…` (8 line groups) | MTA GTFS-realtime | 30 s |
| `weather-alerts` | National Weather Service: county NYC059, zones NYZ177 and NYZ179 | 60 s |
| `tides` (level and height above prediction) | NOAA, Kings Point | 6 min |
| `water-levels` | USGS Water Data API | 15 min |
| `disaster-declarations` | OpenFEMA | daily |

`nassau_feeds/data` holds the county boundary (Overture / OpenStreetMap, ODbL) and the LIRR stations and branches
(MTA timetable). `scripts/build_reference.py` rebuilds both.

```bash
pip install -e ".[dev]"
pytest
python -m nassau_feeds        # calls every source once and prints its status
```

## Rules

- Each result is `live`, `stale` (last good data, with its time) or `unavailable`. Connectors never fill a gap with
  made-up values. Emergency incidents have no open source in Nassau; if the portal shows any, label them "Simulated".
- MTA: browsers must get the data from our server, never from MTA's. Say so when it is over a minute old. The logo and
  maps need a licence.
- USGS: the older `waterservices.usgs.gov` is being shut down in early 2027, so it is not used.
- NICE bus and subwaze.io are not connected. No documented live feed for NICE or API for subwaze.io has been confirmed;
  subwaze.io says it uses the same MTA feeds as this package.
