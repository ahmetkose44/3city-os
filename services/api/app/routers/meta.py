from fastapi import APIRouter, Header

from .. import auth, config
from ..auth import ROLES
from ..db import pool
from .common import Ident, Identity, tenant_tx

router = APIRouter(tags=["meta"])


@router.get("/health")
def health():
    with pool().connection() as c:
        c.execute("SELECT 1")
    return {"ok": True}


@router.get("/api/v1/auth/config")
def auth_config():
    """Arayüzün oturum kipini öğrendiği açık uç. Gizli bilgi içermez."""
    return {"mode": config.AUTH_MODE, "url": config.OIDC_PUBLIC_URL, "realm": config.OIDC_REALM,
            "client_id": config.OIDC_CLIENT_ID}


@router.get("/api/v1/meta")
def meta(me: Identity = Ident, authorization: str | None = Header(default=None)):
    with tenant_tx(me.tenant) as c:
        tenants = c.execute("SELECT id, name, short_name, kind, district_code FROM tenant ORDER BY kind DESC, id").fetchall()
    if config.AUTH_MODE == "oidc":
        claims = auth.decode_token(auth.bearer(authorization))
        have = set((claims.get("realm_access") or {}).get("roles") or [])
        my_roles = [r for r in auth.ROLE_PRIORITY if r in have]
        groups = [str(g).strip("/").split("/")[-1] for g in claims.get("groups") or []]
        home = next((g for g in groups if g in config.TENANTS), me.tenant)
        my_tenants = list(config.TENANTS) if home == config.METRO else [home]
        name = claims.get("name") or me.user
    else:
        my_roles, my_tenants, name = list(ROLES), list(config.TENANTS), me.user
    return {"tenants": tenants, "roles": ROLES, "me": me.__dict__, "auth_mode": config.AUTH_MODE,
            "my_roles": my_roles, "my_tenants": my_tenants, "display_name": name,
            "attribution": "Harita verisi: Overture Maps Foundation, © OpenStreetMap katkıcıları (ODbL). "
                           "Arazi: AWS Terrain Tiles (Mapzen)."}


# Her veri kaynağının canlı mı temsili mi olduğu ve son güncellemesi. Üst bant ve "Veri kaynakları" kartı bunu kullanır.
_SOURCES = [
    # anahtar, ad, canlı sayımı ve son zaman, temsili sayımı (sorgular yönetici gerektirmez; RLS kiracıya göre süzer)
    ("traffic_speed", "Trafik hızları",
     "SELECT count(DISTINCT road_id) AS n, max(ts) AS last FROM traffic_speed_obs WHERE ts > now() - interval '30 minutes' AND minutes_ahead = 0",
     None, "TomTom"),
    ("traffic_incidents", "Trafik olayları",
     "SELECT count(*) AS n, max(seen_at) AS last FROM traffic_incident_ext WHERE seen_at > now() - interval '2 hours'",
     None, "TomTom"),
    ("earthquakes", "Deprem",
     "SELECT count(*) FILTER (WHERE source <> 'mock') AS n, max(ts) FILTER (WHERE source <> 'mock') AS last FROM earthquake_event",
     "SELECT count(*) AS n FROM earthquake_event WHERE source = 'mock'", "AFAD / USGS"),
    ("cameras", "Kavşak kameraları",
     "SELECT count(*) AS n, max(o.ts) AS last FROM traffic_camera_obs o WHERE NOT o.is_mock AND o.ts > now() - interval '30 minutes'",
     "SELECT count(*) AS n FROM traffic_camera WHERE is_mock", None),
    ("sensors", "Su ve hava sensörleri",
     "SELECT count(*) AS n, max(ts) AS last FROM observation WHERE source <> 'mock' AND ts > now() - interval '2 hours'",
     "SELECT count(*) AS n FROM observation WHERE source = 'mock' AND ts > now() - interval '2 hours'", None),
    ("air_micro", "Mikro hava sensörleri",
     "SELECT count(*) AS n, max(ts) AS last FROM air_reading WHERE NOT is_mock AND ts > now() - interval '2 hours'",
     "SELECT count(*) AS n FROM air_sensor WHERE is_mock", None),
    ("transit", "Toplu taşıma araçları",
     "SELECT count(*) FILTER (WHERE NOT is_mock) AS n, max(updated_at) FILTER (WHERE NOT is_mock) AS last FROM vehicle "
     "WHERE kind IN ('tram', 'bus') AND updated_at > now() - interval '10 minutes'",
     "SELECT count(*) AS n FROM vehicle WHERE is_mock AND kind IN ('tram', 'bus')", "GTFS-Realtime"),
    ("teams", "Saha ekipleri",
     "SELECT count(*) FILTER (WHERE NOT is_mock) AS n, NULL::timestamptz AS last FROM field_team WHERE unit NOT IN ('grid', 'muhtar')",
     "SELECT count(*) AS n FROM field_team WHERE is_mock AND unit NOT IN ('grid', 'muhtar')", None),
    ("muhtars", "Mahalle muhtarları",
     "SELECT count(*) AS n, max(source_date)::timestamptz AS last FROM field_team WHERE unit = 'muhtar'",
     None, "belediye siteleri"),
    ("night_lights", "Gece ışığı (elektrik)",
     "SELECT count(DISTINCT cell_id) AS n, max(night)::timestamptz AS last FROM ntl_night WHERE night > current_date - 5",
     None, "NASA Black Marble"),
    ("weather", "Hava tahmini",
     "SELECT count(DISTINCT point_id) AS n, max(fetched_at) AS last FROM weather_forecast WHERE fetched_at > now() - interval '3 hours'",
     None, "Open-Meteo"),
    ("air_s5p", "Uydu hava kirliliği",
     "SELECT count(DISTINCT zone_id) AS n, max(day)::timestamptz AS last FROM air_s5p WHERE mean IS NOT NULL AND day > current_date - 7",
     None, "Sentinel-5P"),
    ("heat", "Isı adası (yaz)",
     "SELECT count(*) AS n, max(fetched_at) AS last FROM heat_lst WHERE mean_c IS NOT NULL",
     None, "Landsat 8-9"),
    ("complaints", "İhbar ve şikâyetler",
     "SELECT count(*) AS n, max(created_at) AS last FROM complaint WHERE NOT is_mock",
     "SELECT count(*) AS n FROM complaint WHERE is_mock", None),
]


@router.get("/api/v1/data-status")
def data_status(me: Identity = Ident):
    """Kaynak bazında canlı / temsili durum. canlı: son dönemde gerçek kayıt var; temsili: yalnız TEMSİLİ kayıt."""
    out = []
    with tenant_tx(me.tenant) as c:
        for key, name, live_sql, mock_sql, provider in _SOURCES:
            lv = c.execute(live_sql).fetchone()
            mk = c.execute(mock_sql).fetchone()["n"] if mock_sql else 0
            state = "canli" if lv["n"] else ("temsili" if mk else "yok")
            out.append({"key": key, "name": name, "state": state, "live_n": lv["n"], "mock_n": mk,
                        "last": lv["last"], "provider": provider if state == "canli" else None})
        # Copernicus kaynaklarında kapsama ve aylık işlem birimi (PU)
        from ..env import cdse
        if cdse.enabled():
            pu = f"bu ay {cdse.pu_used(c):.0f} / {config.CDSE_PU_BUDGET:.0f} PU"
            cov = c.execute("""SELECT count(*) AS a, count(mean) AS v FROM air_s5p
                               WHERE gas='NO2' AND day > current_date - 30""").fetchone()
            cells = c.execute("SELECT count(*) AS n FROM grid_cell").fetchone()["n"]
            hp = c.execute("SELECT count(*) AS n FROM heat_lst WHERE period = (SELECT max(period) FROM heat_lst)").fetchone()["n"]
            for s in out:
                if s["key"] == "air_s5p":
                    s["detail"] = (f"NO₂ son 30 gün: %{round(100 * cov['v'] / cov['a'])} ölçüm dolu · " if cov["a"] else "") + pu
                elif s["key"] == "heat":
                    s["detail"] = f"{hp}/{cells} mahalle alındı · {pu}"
    live = [s["name"] for s in out if s["state"] == "canli"]
    mock = [s["name"] for s in out if s["state"] == "temsili"]
    return {"sources": out, "live": live, "mock": mock,
            "summary": "Canlı veri" if not mock else ("Temsili veri" if not live else "Kısmen canlı")}
