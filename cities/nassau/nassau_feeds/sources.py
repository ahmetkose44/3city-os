"""Addresses, zones and attribution for every Nassau source. No source here needs an API key."""
import os

MTA = os.environ.get("MTA_BASE_URL", "https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds").rstrip("/")
LIRR_TRIPS = f"{MTA}/lirr%2Fgtfs-lirr"
LIRR_ALERTS = f"{MTA}/camsys%2Flirr-alerts"
SUBWAY_ALERTS = f"{MTA}/camsys%2Fsubway-alerts"
# One feed per group of lines; the numbered lines and the 42 St shuttle share the unsuffixed feed.
SUBWAY_TRIPS = {g: f"{MTA}/nyct%2Fgtfs{s}" for g, s in {
    "1234567S": "", "ACE": "-ace", "BDFM": "-bdfm", "G": "-g", "JZ": "-jz", "L": "-l", "NQRW": "-nqrw", "SIR": "-si",
}.items()}
LIRR_STATIC = "https://rrgtfsfeeds.s3.amazonaws.com/gtfslirr.zip"

NWS_ALERTS = os.environ.get("NWS_ALERTS_URL", "https://api.weather.gov/alerts/active")
# County code plus both forecast zones: winter and coastal flood products are issued by zone, not by county.
NWS_ZONES = ("NYC059", "NYZ177", "NYZ179")

NOAA_TIDES = os.environ.get("NOAA_TIDES_URL", "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter")
TIDE_STATION = {"id": "8516945", "name": "Kings Point, NY", "lat": 40.8103, "lon": -73.7649}

# waterservices.usgs.gov is being shut down in early 2027, so this uses its replacement.
USGS_LATEST = os.environ.get(
    "USGS_LATEST_URL", "https://api.waterdata.usgs.gov/ogcapi/v0/collections/latest-continuous/items")
USGS_PARAMETERS = {"00065": "Gage height", "00060": "Streamflow", "62620": "Tidal elevation (NAVD88)"}

FEMA_DECLARATIONS = os.environ.get(
    "FEMA_DECLARATIONS_URL", "https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries")
STATE_FIPS, COUNTY_FIPS = "36", "059"

USER_AGENT = os.environ.get("NASSAU_USER_AGENT", "3city-os-nassau/0.1")

ATTRIBUTION = {
    "mta": "Data from the MTA, stored and redistributed by this server. Not licensed or endorsed by the MTA.",
    "nws": "National Weather Service",
    "noaa": "NOAA CO-OPS Tides & Currents",
    "usgs": "U.S. Geological Survey. Provisional data are subject to revision.",
    "fema": "OpenFEMA. FEMA and the federal government cannot vouch for data or analyses derived from it.",
}
