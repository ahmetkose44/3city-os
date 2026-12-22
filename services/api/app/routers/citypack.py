"""Şehir paketi uçları: arayüz ayarları (açık), genel GTFS-Realtime toplu taşıma ve resmî hava uyarıları."""
from fastapi import APIRouter

from .. import city
from .common import Ident, Identity, feature_collection, tenant_tx

router = APIRouter(tags=["city-pack"])


@router.get("/api/v1/city/config")
def city_config():
    """Arayüzün açılışta okuduğu şehir özeti (dil, harita merkezi, belediyeler, birim adları). Gizli bilgi yok."""
    return city.public()


@router.get("/api/v1/transit/rt")
def transit_rt(me: Identity = Ident):
    """GTFS-Realtime akışları: akış durumu, en çok geciken seferler, etkin uyarılar, araç konumları."""
    with tenant_tx(me.tenant) as c:
        feeds = c.execute("SELECT * FROM transit_rt_feed ORDER BY feed").fetchall()
        late = c.execute("""SELECT feed, trip_id, route_id, delay_s, next_stop, next_time FROM transit_rt_trip
                            WHERE delay_s IS NOT NULL ORDER BY delay_s DESC LIMIT 20""").fetchall()
        stats = c.execute("""SELECT feed, count(*) AS trips, count(*) FILTER (WHERE delay_s >= 300) AS late5,
                                    round(avg(delay_s))::int AS mean_delay_s FROM transit_rt_trip GROUP BY feed""").fetchall()
        alerts = c.execute("""SELECT feed, id, header, effect, routes, starts_at, ends_at FROM transit_rt_alert
                              WHERE ends_at IS NULL OR ends_at > now() ORDER BY starts_at DESC NULLS LAST LIMIT 30""").fetchall()
        veh = c.execute("""SELECT feed, vehicle_id AS id, route_id, trip_id, bearing, ts, ST_AsGeoJSON(geom)::json AS geom
                           FROM transit_rt_vehicle WHERE geom IS NOT NULL""").fetchall()
    configured = [{"id": f["id"], "name": f["name"]} for f in city.SOURCES.get("transit_gtfs_rt", [])]
    return {"configured": configured, "feeds": feeds, "stats": stats, "late": late, "alerts": alerts,
            "vehicles": feature_collection(veh)}


@router.get("/api/v1/env/weather-alerts")
def weather_alerts(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""SELECT id, source, event, severity, urgency, level, headline, area, sender, instruction, url, onset, expires
                            FROM weather_alert_ext WHERE expires IS NULL OR expires > now()
                            ORDER BY (level = 'alert') DESC, onset""").fetchall()
    return {"enabled": bool(city.SOURCES.get("weather_alerts")), "sources": city.SOURCES.get("weather_alerts", []),
            "alerts": rows}
