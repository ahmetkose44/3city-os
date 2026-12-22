"""Uyarı oluşturma ve hedef kitle hesabı (API ve işçi ortak kullanır)."""
import json

from .. import city
from . import cap, ipaws

EVENTS = {"earthquake", "air", "water_outage", "fire", "flood", "other"}
SEVERITIES = {"Minor", "Moderate", "Severe", "Extreme"}
CHANNELS = {"sms", "push", "email"}


def audience(conn, tenant: str, neighborhoods: list[str], channels: list[str]) -> dict:
    """Hedef kitle: seçili mahalleler (boşsa kiracının tamamı), kanal başına kişi sayısı."""
    rows = conn.execute("""
        SELECT ch, count(*) AS n FROM subscriber s, unnest(s.channels) ch
        WHERE (is_metro(%(t)s) OR s.tenant_id = %(t)s)
          AND (cardinality(%(nb)s::text[]) = 0 OR s.neighborhood_id = ANY(%(nb)s))
          AND ch = ANY(%(ch)s) GROUP BY ch""", {"t": tenant, "nb": neighborhoods, "ch": channels}).fetchall()
    by = {r["ch"] if isinstance(r, dict) else r[0]: (r["n"] if isinstance(r, dict) else r[1]) for r in rows}
    people = conn.execute("""
        SELECT count(*) AS n FROM subscriber s WHERE (is_metro(%(t)s) OR s.tenant_id = %(t)s)
          AND (cardinality(%(nb)s::text[]) = 0 OR s.neighborhood_id = ANY(%(nb)s)) AND s.channels && %(ch)s""",
                          {"t": tenant, "nb": neighborhoods, "ch": channels}).fetchone()
    return {"by_channel": by, "people": people["n"] if isinstance(people, dict) else people[0]}


def create_alert(conn, tenant: str, actor: str, params: dict, action_id=None) -> str:
    """Kuyruğa uyarı ekler. params: event, severity, headline, body, neighborhoods[], channels[]"""
    event = params.get("event", "other")
    sev = params.get("severity", "Moderate")
    nbs = list(params.get("neighborhoods") or [])
    chans = [c for c in params.get("channels", ["sms", "push", "email"]) if c in CHANNELS]
    if event not in EVENTS or sev not in SEVERITIES or not chans:
        raise ValueError("Geçersiz uyarı parametreleri")
    names = conn.execute("SELECT string_agg(name, ', ' ORDER BY name) AS n FROM neighborhood WHERE id = ANY(%s)",
                         (nbs,)).fetchone()
    names = (names["n"] if isinstance(names, dict) else names[0]) or ("Tüm hizmet alanı" if city.LOCALE == "tr" else "Entire service area")
    hull = conn.execute("""
        SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(ST_ConvexHull(ST_Collect(geom)), 0.002)) AS g FROM neighborhood
        WHERE (cardinality(%(nb)s::text[]) = 0 AND (is_metro(%(t)s) OR tenant_id = %(t)s)) OR id = ANY(%(nb)s)""",
                        {"nb": nbs, "t": tenant}).fetchone()
    g = json.loads((hull["g"] if isinstance(hull, dict) else hull[0]) or "null")
    polys = [" ".join(f"{lat:.4f},{lon:.4f}" for lon, lat in g["coordinates"][0])] if g and g["type"] == "Polygon" else []
    row = conn.execute("SELECT gen_random_uuid() AS id").fetchone()
    aid = str(row["id"] if isinstance(row, dict) else row[0])
    xml = cap.build(aid, f"{tenant}@3city.{city.CITY_ID}", event, sev, params["headline"], params["body"], names, polys,
                    locale=city.LOCALE)
    if city.ALERTS.get("gateway") == "ipaws":        # ABD: IPAWS profili; gönderim FEMA anlaşmasından sonra açılır
        xml = ipaws.profile(xml, params.get("wea_text") or params["headline"])
    conn.execute("INSERT INTO alert (id, tenant_id, action_id, event, severity, headline, body, neighborhoods, channels, "
                 "cap_xml, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                 (aid, tenant, action_id, event, sev, params["headline"], params["body"], nbs, chans, xml, actor))
    return aid
