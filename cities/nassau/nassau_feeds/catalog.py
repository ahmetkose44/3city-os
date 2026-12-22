"""Every Nassau feed in one place. The city package calls FEEDS["lirr"].get()."""
from . import hazards, sources, transit
from .fetch import Feed

_A = sources.ATTRIBUTION
FEEDS: dict[str, Feed] = {f.name: f for f in [
    # MTA terms: say so when data is more than a minute behind. Refresh is 30 s, "stale" covers the rest.
    Feed("lirr", transit.load_lirr, 30, 600, _A["mta"]),
    Feed("lirr-alerts", transit.load_alerts(sources.LIRR_ALERTS), 60, 3600, _A["mta"]),
    Feed("subway-alerts", transit.load_alerts(sources.SUBWAY_ALERTS), 60, 3600, _A["mta"]),
    *[Feed(f"subway-{g}", transit.load_subway(g), 30, 600, _A["mta"]) for g in sources.SUBWAY_TRIPS],
    Feed("weather-alerts", hazards.load_nws, 60, 900, _A["nws"]),
    Feed("tides", hazards.load_tides, 360, 7200, _A["noaa"]),
    Feed("water-levels", hazards.load_usgs, 900, 21600, _A["usgs"]),
    Feed("disaster-declarations", hazards.load_fema, 86400, 7 * 86400, _A["fema"]),
]}
