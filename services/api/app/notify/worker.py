"""Bildirim işçisi: kuyruktaki uyarıları SMS / push / e-posta ile gönderir ve otomatik kuralları çalıştırır.

Otomatik kurallar uyarıyı doğrudan GÖNDERMEZ; iki aşamalı onay kuyruğuna taslak önerir (insan onayı).
İstisna: ALERT_AUTO_SEND_QUAKE_M (docker varsayılanı 5.0, Ahmet Bey'in kararı) ve üstü depremde uyarı onaysız gider.
Çalıştırma: python -m app.notify.worker
"""
import json
import os
import time

import psycopg
from psycopg.rows import dict_row

from .. import audit, city, config
from . import channels, service

# Ortamda yoksa şehir paketindeki değer (Malatya 5.0, Nassau 0 = hiç). 0 ya da boş: kapalı.
AUTO_SEND_M = float(os.environ.get("ALERT_AUTO_SEND_QUAKE_M") or city.ALERTS.get("quake_auto_send_m") or 0) or None
QUAKE_RULE_M = float(os.environ.get("ALERT_RULE_QUAKE_M", "4.0"))
AIR_RULE_PM10 = float(os.environ.get("ALERT_RULE_PM10", "100"))
ACTOR = "sistem.kural"

SENDER = " · ".join([next(t["name"] for t in city.TENANTS_FULL if t["id"] == city.METRO), city.BRAND.get("name", "3City OS")])
EMAIL_TEXT = {"tr": "Sayın {name},\n\n{body}\n\n{headline}\n{sender}\nBu iletiyi KVKK kapsamındaki uyarı aboneliğiniz nedeniyle aldınız.",
              "en": "Dear {name},\n\n{body}\n\n{headline}\n{sender}\nYou receive this message because you subscribed to alerts."}


def deliver(conn, alert: dict) -> dict:
    subs = conn.execute("""
        SELECT * FROM subscriber s WHERE (is_metro(%(t)s) OR s.tenant_id = %(t)s)
          AND (cardinality(%(nb)s::text[]) = 0 OR s.neighborhood_id = ANY(%(nb)s))""",
                        {"t": alert["tenant_id"], "nb": alert["neighborhoods"]}).fetchall()
    stats: dict[str, int] = {}
    sms_text = f"{alert['headline']}. {alert['body']}"[:300]
    for s in subs:
        for ch in alert["channels"]:
            if ch not in s["channels"]:
                continue
            try:
                if ch == "sms" and s["phone"]:
                    r = channels.send_sms(s["phone"], sms_text)
                elif ch == "push" and s["push_token"]:
                    r = channels.send_push(s["push_token"], alert["headline"], alert["body"])
                elif ch == "email" and s["email"]:
                    r = channels.send_email(s["email"], f"[{alert['severity']}] {alert['headline']}",
                                            EMAIL_TEXT.get(city.LOCALE, EMAIL_TEXT["en"]).format(
                                                name=s["full_name"], body=alert["body"], headline=alert["headline"], sender=SENDER))
                else:
                    continue
                status, err = r["status"], None
            except Exception as e:  # sağlayıcı hatası: kaydet, devam et
                r, status, err = {"provider": ch, "ref": None}, "failed", str(e)[:200]
            conn.execute("INSERT INTO alert_delivery (alert_id, subscriber_id, channel, status, provider, provider_ref, error) "
                         "VALUES (%s,%s,%s,%s,%s,%s,%s)", (alert["id"], s["id"], ch, status, r["provider"], r.get("ref"), err))
            key = f"{ch}:{status}"
            stats[key] = stats.get(key, 0) + 1
    return stats


def process_queue(conn):
    while True:
        a = conn.execute("SELECT * FROM alert WHERE status='queued' ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED").fetchone()
        if not a:
            conn.commit()
            return
        conn.execute("UPDATE alert SET status='sending' WHERE id=%s", (a["id"],))
        stats = deliver(conn, a)
        failed = sum(v for k, v in stats.items() if k.endswith(":failed"))
        sent = sum(v for k, v in stats.items() if k.endswith(":sent"))
        conn.execute("UPDATE alert SET status=%s, sent_at=now() WHERE id=%s", ("failed" if failed and not sent else "sent", a["id"]))
        audit.append(conn, ACTOR, a["tenant_id"], "alert.delivered", {"alert": str(a["id"]), "stats": stats})
        conn.commit()
        print(f"Uyarı gönderildi {a['id']}: {stats}")


def fire_once(conn, rule: str, key: str) -> bool:
    r = conn.execute("INSERT INTO rule_fire (rule, key) VALUES (%s,%s) ON CONFLICT DO NOTHING RETURNING 1", (rule, key)).fetchone()
    return r is not None


def propose(conn, params: dict, reason: str):
    r = conn.execute("INSERT INTO action_request (tenant_id, origin_tenant, action, target, params, reason, proposed_by) "
                     "VALUES (%s,%s,'mass_alert',%s,%s::jsonb,%s,%s) RETURNING id",
                     (config.METRO, config.METRO, params["headline"], json.dumps(params, ensure_ascii=False), reason, ACTOR)).fetchone()
    audit.append(conn, ACTOR, config.METRO, "action.propose", {"id": str(r["id"]), "action": "mass_alert", "rule": reason})


def run_rules(conn):
    # 1) Deprem: şehir merkezine 100 km içinde M >= eşik
    for q in conn.execute("""
        SELECT id, magnitude, location, source FROM earthquake_event
        WHERE magnitude >= %s AND ts > now() - interval '2 hours'
          AND ST_DWithin(geom::geography, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography, 100000)""",
                          (min(QUAKE_RULE_M, AUTO_SEND_M or 99), *city.CITY["center"])).fetchall():
        if not fire_once(conn, "quake", q["id"]):
            continue
        params = {"event": "earthquake", "severity": "Severe" if q["magnitude"] >= 5 else "Moderate",
                  "headline": city.say(f"M{q['magnitude']:.1f} deprem: {q['location']}", f"M{q['magnitude']:.1f} earthquake: {q['location']}"),
                  "body": city.say("Sakin olun, binalardan çıkarken asansör kullanmayın, en yakın toplanma alanına gidin. "
                                   f"Hasar ihbarı için 112 veya {city.HOTLINE.get('name', '')}.",
                                   "Stay calm, do not use elevators when leaving buildings, go to the nearest assembly area. "
                                   "To report damage call 911."), "neighborhoods": [], "channels": ["sms", "push", "email"]}
        if AUTO_SEND_M and q["magnitude"] >= AUTO_SEND_M:
            aid = service.create_alert(conn, config.METRO, ACTOR, params)
            audit.append(conn, ACTOR, config.METRO, "alert.auto_send", {"alert": aid, "quake": q["id"]})
        elif q["magnitude"] >= QUAKE_RULE_M:
            propose(conn, params, f"Otomatik kural: M{q['magnitude']:.1f} deprem ({q['source']})")
    # 2) Hava: istasyon PM10 > eşik → istasyonun ilçesindeki mahallelere uyarı taslağı (6 saatte bir)
    for s in conn.execute("""
        SELECT a.id, a.name, a.district_code, o.value FROM asset a
        JOIN LATERAL (SELECT value FROM observation WHERE entity_id=a.id AND attr='pm10' ORDER BY ts DESC LIMIT 1) o ON true
        WHERE a.type='AirQualityObserved' AND o.value > %s""", (AIR_RULE_PM10,)).fetchall():
        if not fire_once(conn, "air", f"{s['id']}:{int(time.time() // 21600)}"):
            continue
        nbs = [r["id"] for r in conn.execute("SELECT n.id FROM neighborhood n JOIN tenant t ON t.id=n.tenant_id "
                                             "WHERE t.district_code=%s", (s["district_code"],)).fetchall()]
        propose(conn, {"event": "air", "severity": "Moderate", "headline": city.say(f"Hava kirliliği uyarısı: {s['name']}", f"Air pollution alert: {s['name']}"),
                       "body": city.say(f"PM10 {s['value']:.0f} µg/m³. Hassas gruplar dış ortamda uzun süre kalmasın, "
                                        "sobalı ısınmada kaliteli yakıt kullanın.",
                                        f"PM10 {s['value']:.0f} µg/m³. Sensitive groups should avoid long periods outdoors."), "neighborhoods": nbs, "channels": ["push", "email"]},
                f"Otomatik kural: PM10 > {AIR_RULE_PM10:.0f}")
    conn.commit()


def callbacks() -> dict[str, str]:
    return {k.strip(): v.strip() for k, v in (p.split("=", 1) for p in os.environ.get("INTAKE_CALLBACKS", "").split(",") if "=" in p)}


def process_notices(conn):
    """Vatandaşa durum bildirimi: kayıt çağrı merkezinden geldiyse ona imzalı geri çağrı (Open311 durum güncellemesi),
    belediye uygulamasından geldiyse anlık bildirim. Telefon numarası 3City'de tutulmaz."""
    import httpx

    from ..intake.security import secrets, sign
    rows = conn.execute("""SELECT n.id, n.kind, n.text, k.id AS cid, k.channel, k.source_system, k.external_id, k.citizen_ref
                           FROM citizen_notice n JOIN complaint k ON k.id = n.complaint_id
                           WHERE n.status='queued' ORDER BY n.id LIMIT 50 FOR UPDATE OF n SKIP LOCKED""").fetchall()
    cbs, keys = callbacks(), secrets()
    for r in rows:
        status, via, err = "logged", "kayıt", None
        try:
            if r["source_system"] and r["source_system"] in cbs:
                body = json.dumps({"service_request_id": r["external_id"], "status": "closed" if r["kind"] == "resolved" else "open",
                                   "status_notes": r["text"], "status_detail": r["kind"], "complaint_id": r["cid"]},
                                  ensure_ascii=False).encode()
                ts = str(int(time.time()))
                httpx.post(cbs[r["source_system"]], content=body, timeout=10, headers={
                    "Content-Type": "application/json", "X-3City-Timestamp": ts,
                    "X-3City-Signature": sign(keys.get(r["source_system"], ""), ts, body)}).raise_for_status()
                status, via = "sent", f"{r['source_system']} geri çağrı"
            elif r["channel"] == "mobil" and r["citizen_ref"]:
                res = channels.send_push(r["citizen_ref"], city.say("Talebiniz", "Your request"), r["text"])
                status, via = ("sent" if res["provider"] != "log" else "logged"), "uygulama bildirimi"
        except Exception as e:  # noqa: BLE001  geri çağrı hatası: kaydet, sonra tekrar denenmez (iz kalır)
            status, err = "failed", str(e)[:200]
        conn.execute("UPDATE citizen_notice SET status=%s, via=%s, error=%s, sent_at=now() WHERE id=%s",
                     (status, via, err, r["id"]))
    conn.commit()


def main():
    print("Bildirim işçisi başladı.", "Otomatik gönderim eşiği:", AUTO_SEND_M or "kapalı (yalnızca onaylı gönderim)")
    while True:
        try:
            with psycopg.connect(config.ADMIN_DATABASE_URL, row_factory=dict_row) as conn:
                while True:
                    run_rules(conn)
                    process_queue(conn)
                    process_notices(conn)
                    time.sleep(5)
        except psycopg.OperationalError as e:
            print("Veritabanı bağlantısı yok, 5 sn sonra tekrar:", e)
            time.sleep(5)


if __name__ == "__main__":
    main()
