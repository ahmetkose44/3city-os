"""Kent altyapısı, toplu taşıma, canlı araçlar, kent işletmesi ve şehre gelişler.

- Altyapı: enerji hatları, direkler, trafo, santral, iletişim kulesi gerçek (OpenStreetMap). Su, doğalgaz, fiber
  güzergâhları kurum verisi gelene kadar yol sınıfına göre ŞEMATİK (haritada yol katmanından çizilir).
- Araçlar: vehicle tablosu, fleet servisi 3 sn'de bir günceller. Gerçek kurulumda araç takip (GPS/AVL) ve
  toplu taşıma GTFS-Realtime akışı bu tabloyu besler.
- Gelişler: Malatya Havalimanı (DHMİ) ve Maşti şehirlerarası otobüs terminali; sefer listesi TEMSİLİ.
"""
import hashlib
from datetime import date, datetime, timezone

from fastapi import APIRouter, Query

from ..integrations import airports as air
from ..integrations import external as X
from .common import Ident, Identity, feature_collection, tenant_tx
from .. import city as _city, demo

router = APIRouter(prefix="/api/v1/city", tags=["city-ops"])
TR = _city.tz()  # şehrin saat dilimi (şehir paketi; adı geçmişten kalma)

INFRA_KINDS = {"pl": "Enerji nakil hattı", "pt": "Direk", "ss": "Trafo merkezi", "pp": "Santral", "gen": "Üretim tesisi",
               "ct": "İletişim kulesi", "pi": "Boru hattı", "dam": "Baraj", "rs": "Raylı sistem istasyonu", "bs": "Otogar",
               "sig": "Trafik sinyali"}
VEHICLE_KINDS = {"tram": ("Trambüs", "#00a888"), "bus": ("Otobüs", "#2fd07a"), "zabita": ("Zabıta", "#257de0"),
                 "itfaiye": ("İtfaiye", "#ec4647"), "hizmet": ("Belediye hizmet", "#f2a600"), "tuzlama": ("Tuzlama", "#f4f4f4")}
NETWORKS = {  # şematik şebekeler: yol sınıfları (kurum GIS verisi gelince gerçek hatla değişir)
    "elek": {"name": "Elektrik (OSM, gerçek)", "color": "#ec4647", "real": True},
    "su": {"name": "İçme suyu ana hat (şematik)", "color": "#3a9fd8", "classes": ["trunk", "primary", "secondary"]},
    "kanal": {"name": "Kanalizasyon kolektörü (şematik)", "color": "#8d6e4f", "classes": ["primary", "secondary", "tertiary"]},
    "gaz": {"name": "Doğalgaz dağıtım (şematik)", "color": "#f2a600", "classes": ["primary", "secondary", "tertiary"]},
    "fiber": {"name": "Fiber internet omurgası (şematik)", "color": "#8a6fe0", "classes": ["primary", "secondary"]},
    "ilet": {"name": "İletişim kuleleri (OSM, gerçek)", "color": "#00a888", "real": True},
}


def day(d) -> str:
    """Kısa tarih: Türkçe pakette 24.12, diğerlerinde Dec 24."""
    return f"{d:%d.%m}" if _city.LOCALE == "tr" else f"{d:%b} {d.day}"


CONFLICT_DAYS = 120  # asfalt yenilemeden sonra bu süre içinde aynı yola kazı: kritik çakışma


@router.get("/infra")
def infra(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("SELECT id, kind, name, ST_AsGeoJSON(geom) AS geom FROM infra_feature").fetchall()
        counts = c.execute("SELECT kind, count(*) AS n, round(sum(CASE WHEN GeometryType(geom) LIKE '%%LINE%%' "
                           "THEN ST_Length(geom::geography) ELSE 0 END)/1000) AS km FROM infra_feature GROUP BY 1").fetchall()
    fc = feature_collection(rows)
    return {**fc, "kinds": INFRA_KINDS, "networks": NETWORKS,
            "summary": [{"kind": r["kind"], "name": INFRA_KINDS.get(r["kind"], r["kind"]), "count": r["n"], "km": r["km"]}
                        for r in counts],
            "source": "OpenStreetMap (ODbL): enerji ve iletişim altyapısı gerçek; su, kanalizasyon, doğalgaz ve fiber "
                      "güzergâhları kurum verisi gelene kadar şematik"}


@router.get("/aykome")
def aykome(me: Identity = Ident):
    """Kazı izni çakışmaları: aynı yolda asfalt sonrası kazı (kritik) veya tarihleri örtüşen kazılar (ortak kanal)."""
    with tenant_tx(me.tenant) as c:
        w = c.execute("""SELECT id, owner_org, work, road_name, starts_on, ends_on, kind FROM road_work
                         WHERE kind IN ('permit','planned') ORDER BY road_name, starts_on""").fetchall()
    return {"permits": [dict(r) for r in w], "conflicts": conflicts([dict(r) for r in w])}


def conflicts(works: list[dict]) -> list[dict]:
    out = []
    for i, a in enumerate(works):
        for b in works[i + 1:]:
            if a["road_name"] != b["road_name"] or a["owner_org"] == b["owner_org"]:
                continue
            first, second = sorted((a, b), key=lambda x: x["starts_on"])
            if "asfalt" in first["work"].lower() and 0 <= (second["starts_on"] - first["ends_on"]).days <= CONFLICT_DAYS:
                out.append({"level": "crit", "road": a["road_name"], "a": first["id"], "b": second["id"],
                            "text": f"{first['road_name']}: {first['owner_org']} asfaltı {day(first['ends_on'])} bitiyor, "
                                    f"{second['owner_org']}, {day(second['starts_on'])} tarihinde kazacak. "
                                    f"Kazıyı asfalttan önceye almak yeni asfaltı korur."})
            elif first["ends_on"] >= second["starts_on"]:
                out.append({"level": "warn", "road": a["road_name"], "a": first["id"], "b": second["id"],
                            "text": f"{first['road_name']}: {first['owner_org']} ve {second['owner_org']} kazıları aynı "
                                    f"tarihlerde. Ortak kanal açılırsa yol bir kez kazılır."})
    return out


@router.get("/transit")
def transit(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        lines = c.execute("SELECT id, name, mode, color, km, vehicles, is_mock, ST_AsGeoJSON(geom) AS geom FROM transit_line").fetchall()
        stops = c.execute("SELECT line_id || '-' || seq AS id, line_id, seq, name, at_km, ST_AsGeoJSON(geom) AS geom "
                          "FROM transit_stop ORDER BY line_id, seq").fetchall()
        veh = c.execute("""SELECT line_id, count(*) AS n, round(avg(delay_min)::numeric,1) AS delay, round(avg(load_pct)::numeric) AS load,
                                  max(delay_min) AS max_delay FROM vehicle WHERE line_id IS NOT NULL GROUP BY 1""").fetchall()
    stats = {r["line_id"]: r for r in veh}
    lfc = feature_collection(lines)
    for f in lfc["features"]:
        s = stats.get(f["id"]) or {}
        f["properties"].update({"avg_delay_min": s.get("delay"), "avg_load_pct": s.get("load"), "max_delay_min": s.get("max_delay")})
    return {"lines": lfc, "stops": feature_collection(stops),
            "source": TRANSIT_SOURCE}


@router.get("/fleet")
def fleet(kind: list[str] | None = Query(default=None), me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""SELECT v.id, v.tenant_id, v.kind, v.name, v.plate, v.line_id, l.name AS line_name, v.status,
                                   round(v.speed_kmh::numeric) AS speed_kmh, round(v.heading::numeric) AS heading,
                                   round(v.load_pct::numeric) AS load_pct, round(v.delay_min::numeric, 1) AS delay_min,
                                   v.next_stop, round(v.fuel_pct::numeric) AS fuel_pct, round(v.km_today::numeric, 1) AS km_today,
                                   round(v.salt_t::numeric, 1) AS salt_t, v.is_mock, v.updated_at, ST_AsGeoJSON(v.geom) AS geom
                            FROM vehicle v LEFT JOIN transit_line l ON l.id = v.line_id
                            WHERE %(k)s::text[] IS NULL OR v.kind = ANY(%(k)s)""", {"k": kind}).fetchall()
    fc = feature_collection(rows)
    summary = {}
    for r in rows:
        s = summary.setdefault(r["kind"], {"kind": r["kind"], "name": VEHICLE_KINDS[r["kind"]][0],
                                           "color": VEHICLE_KINDS[r["kind"]][1], "total": 0, "active": 0})
        s["total"] += 1
        s["active"] += r["status"] not in ("garajda", "istasyonda", "nöbette")
    return {**fc, "kinds": {k: {"name": v[0], "color": v[1]} for k, v in VEHICLE_KINDS.items()},
            "summary": list(summary.values())}


# ---------- kent işletmesi ----------
FROST = [("Bu gece", -6, 0.85), ("Yarın gece", -3, 0.55), ("2 gün sonra", -8, 0.9), ("3 gün sonra", -1, 0.3)]
SALT_T_PER_NIGHT = (120, 160)  # sabit + risk × değişken (ton), Büyükşehir ana arterleri (TEMSİLİ)


def salt_need(risk: float) -> float:
    return SALT_T_PER_NIGHT[0] + SALT_T_PER_NIGHT[1] * risk


@router.get("/ops")
def ops(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        tanks = c.execute("""SELECT a.id, a.name, (a.props->>'capacity_m3')::float AS capacity_m3,
              (SELECT value FROM observation o WHERE o.entity_id=a.id AND o.attr='level_pct' ORDER BY ts DESC LIMIT 1) AS level_pct,
              (SELECT value FROM observation o WHERE o.entity_id=a.id AND o.attr='level_pct' AND o.ts < now() - interval '1 hour'
                 ORDER BY ts DESC LIMIT 1) AS level_1h,
              (SELECT array_agg(v ORDER BY b) FROM (SELECT time_bucket('1 hour', ts) AS b, round(avg(value)::numeric,1) AS v
                 FROM observation o WHERE o.entity_id=a.id AND o.attr='level_pct' AND o.ts > now() - interval '24 hours'
                 GROUP BY 1) q) AS series
            FROM asset a WHERE a.type='Tank' ORDER BY a.id""").fetchall()
        depots = c.execute("SELECT id, tenant_id, name, round(stock_t::numeric) AS stock_t, capacity_t FROM salt_depot "
                           "WHERE tenant_can_see(tenant_id) OR is_metro(tenant_id) ORDER BY id").fetchall()
        trucks = c.execute("""SELECT id, name, tenant_id, status, round(speed_kmh::numeric) AS speed_kmh, round(salt_t::numeric,1) AS salt_t,
                              round(km_today::numeric,1) AS km_today, ST_X(geom) AS lon, ST_Y(geom) AS lat
                              FROM vehicle WHERE kind='tuzlama' ORDER BY id""").fetchall()
        plant = c.execute("SELECT id, name, capacity_t_h, bitumen_t, aggregate_t, cold_mix_t, produced_today_t FROM asphalt_plant").fetchall()
        works = c.execute("""SELECT id, tenant_id, kind, owner_org, work, road_name, starts_on, ends_on, round(progress::numeric,2) AS progress,
                             status, created_at, ST_X(geom) AS lon, ST_Y(geom) AS lat FROM road_work ORDER BY kind, starts_on""").fetchall()
    tank_rows = []
    for t in tanks:
        lvl, cap = t["level_pct"] or 0, t["capacity_m3"] or 0
        out_m3_h = cap * 0.045
        delta = ((lvl - (t["level_1h"] or lvl)) / 100) * cap
        tank_rows.append({"id": t["id"], "name": t["name"], "capacity_m3": cap, "level_pct": round(lvl, 1),
                          "volume_m3": round(cap * lvl / 100), "in_m3_h": round(max(0, out_m3_h + delta)),
                          "out_m3_h": round(out_m3_h), "autonomy_h": round(cap * lvl / 100 / max(1, out_m3_h), 1),
                          "series": [float(x) for x in (t["series"] or [])], "mock": True})
    stock = sum(float(d["stock_t"]) for d in depots)
    night = sum(salt_need(f[2]) for f in FROST[:3]) / 3
    today = date.today()
    work_rows = [{**dict(w), "age_min": int((datetime.now(timezone.utc) - w["created_at"]).total_seconds() // 60)} for w in works]
    return {
        "tanks": tank_rows,
        "tank_total_m3": sum(t["volume_m3"] for t in tank_rows), "tank_capacity_m3": sum(t["capacity_m3"] for t in tank_rows),
        "winter": {"frost": [{"when": f[0], "temp_c": f[1], "risk": f[2], "salt_need_t": round(salt_need(f[2]))} for f in FROST],
                   "depots": [dict(d) for d in depots], "stock_t": round(stock), "night_need_t": round(night),
                   "nights_left": round(stock / night, 1),
                   "advice": (f"Bu hızla tuz {stock / night:.0f} gece yeter; 2 gün sonraki −8°C için ilave sipariş önerilir."
                              if stock / night < 12 else None),
                   "trucks": [dict(t) for t in trucks],
                   "trucks_active": sum(t["status"] == "tuzlamada" for t in trucks),
                   "km_today": round(sum(float(t["km_today"]) for t in trucks)),
                   "source": "Buzlanma riski MGM tahmini (TEMSİLİ); stok ambar sistemi; araçlar GPS + serpme ünitesi"},
        "asphalt": {"plants": [dict(p) for p in plant], "season_note":
                    "Aralık–Mart arası hava 5°C altında olduğu için sıcak asfalt serimi durur; çukurlar soğuk asfaltla "
                    "yamanır. Bahar programı şikâyet ve çukur verisine göre sıralanır.",
                    "hot_season": today.month in range(4, 12)},
        "works": {"planned": [w for w in work_rows if w["kind"] == "planned"],
                  "urgent": [w for w in work_rows if w["kind"] == "urgent"],
                  "permits": [w for w in work_rows if w["kind"] == "permit"],
                  "conflicts": conflicts([w for w in work_rows if w["kind"] in ("permit", "planned")])},
        "mock": True,
    }


# ---------- gelişler ----------
FLIGHTS = [("Türk Hava Yolları", "İstanbul (IST)", "07:40", 170), ("AJet", "Ankara (ESB)", "08:55", 160),
           ("Pegasus", "İstanbul (SAW)", "10:20", 175), ("AJet", "İstanbul (SAW)", "12:45", 170),
           ("Türk Hava Yolları", "İstanbul (IST)", "14:10", 165), ("SunExpress", "İzmir (ADB)", "15:35", 150),
           ("AJet", "Antalya (AYT)", "17:05", 140), ("Pegasus", "İstanbul (SAW)", "19:25", 180),
           ("Türk Hava Yolları", "İstanbul (IST)", "21:50", 170), ("AJet", "Ankara (ESB)", "23:05", 150)]
BUS_CITIES = ["Ankara", "İstanbul", "Adana", "Gaziantep", "Elazığ", "Kayseri", "Diyarbakır", "Sivas", "İzmir",
              "Kahramanmaraş", "Adıyaman", "Bursa", "Mersin", "Şanlıurfa", "Konya"]
BUS_FIRMS = ["Firma A", "Firma B", "Firma C", "Firma D", "Firma E"]  # anonim: gerçek firma adları terminal verisinden gelir
AIRPORT = (38.0913, 38.4354)  # lon, lat
MASTI = (38.2563, 38.3417)
AIRPORT_NAME, AIRPORT_TO = "Malatya Havalimanı", "Malatya Havalimanı'na"
TERMINAL_NAME, TERMINAL_SHORT = "Maşti Şehirlerarası Otobüs Terminali", "Maşti"
TRANSIT_SOURCE = "T1 trambüs güzergâhı ve durakları gerçek (OSM); otobüs hatları TEMSİLİ, GTFS ile değişecek"
demo.apply("routers.city", globals())


def _h(key: str) -> float:
    return int(hashlib.sha1(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def _hm(m: float) -> str:
    m = int(round(m)) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def arrivals_at(now: datetime) -> dict:
    day = now.strftime("%Y-%m-%d")
    m = now.hour * 60 + now.minute + now.second / 60
    flights = []
    for i, (who, frm, t, cap) in enumerate(FLIGHTS):
        plan = int(t[:2]) * 60 + int(t[3:])
        dl = round(10 + _h(f"d{i}{day}") * 35) if _h(f"f{i}{day}") < 0.25 else 0
        eta, pax = plan + dl, round(cap * (0.72 + _h(f"p{i}{day}") * 0.25))
        d = eta - m
        st = ("İndi" if d < -25 else "İndi, yolcu çıkışı" if d <= 0 else f"Yaklaşıyor · {int(d) + 1} dk" if d < 30
              else f"Rötarlı +{dl} dk" if dl else "Planlandı")
        flights.append({"id": f"U{i}", "airline": who, "from": frm, "planned": _hm(plan), "eta": _hm(eta), "delay_min": dl,
                        "pax": pax, "status": st, "landed": d <= 0, "eta_min": eta})
    buses = []
    for i in range(34):
        plan = 5 * 60 + round(i * (18 * 60 / 34) + _h(f"b{i}{day}") * 20)
        dl = round(5 + _h(f"bx{i}{day}") * 40) if _h(f"bd{i}{day}") < 0.3 else 0
        eta, peron = plan + dl, 1 + int(_h(f"pr{i}") * 32)
        d = eta - m
        st = ("Geldi" if d < -20 else f"Peronda · P{peron}" if d <= 0 else f"Yolda · {max(1, round(d * 1.4))} km" if d < 45
              else f"Gecikmeli +{dl} dk" if dl else "Bekleniyor")
        buses.append({"id": f"B{i}", "firm": BUS_FIRMS[int(_h(f"bf{i}") * len(BUS_FIRMS))],
                      "from": BUS_CITIES[int(_h(f"bc{i}") * len(BUS_CITIES))], "planned": _hm(plan), "eta": _hm(eta),
                      "delay_min": dl, "pax": round(18 + _h(f"bp{i}{day}") * 24), "peron": peron, "status": st,
                      "arrived": d <= 0, "eta_min": eta})
    news = []
    for f in flights:
        if f["eta_min"] <= m < f["eta_min"] + 240:
            news.append({"t": _hm(f["eta_min"]), "kind": "ucak", "sort": f["eta_min"],
                         "text": f"{f['airline']} {f['from']} uçağı {AIRPORT_TO} indi, yaklaşık {f['pax']} yolcu.",
                         "sub": "Havalimanı servisi ve taksi yoğunluğu 30 dk artar"})
        elif 0 < f["eta_min"] - m < 40:
            news.append({"t": _hm(m), "kind": "ucak", "sort": m,
                         "text": f"{f['airline']} {f['from']} uçağı {int(f['eta_min'] - m) + 1} dk sonra iniyor"
                                 + (f" (+{f['delay_min']} dk rötar)." if f["delay_min"] else "."),
                         "sub": f"Tahmini {f['pax']} yolcu; havalimanı otobüsü {_hm(f['eta_min'] + 20)} kalkışa hazır olmalı"})
    for b in buses:
        if b["eta_min"] <= m < b["eta_min"] + 90:
            news.append({"t": _hm(b["eta_min"]), "kind": "otobus", "sort": b["eta_min"],
                         "text": f"{b['from']} otobüsü ({b['firm']}) {TERMINAL_SHORT} terminaline girdi, peron {b['peron']}, ~{b['pax']} yolcu.",
                         "sub": "Terminal–merkez trambüs ve dolmuş aktarması" + (f" · {b['delay_min']} dk gecikmeli" if b["delay_min"] else "")})
    news.sort(key=lambda n: -n["sort"])
    nxt = [f for f in flights if not f["landed"]][:1] + [b for b in buses if not b["arrived"]][:1]
    return {"flights": flights, "buses": buses, "news": news[:14], "next": nxt,
            "places": {"airport": {"name": AIRPORT_NAME, "lon": AIRPORT[0], "lat": AIRPORT[1]},
                       "terminal": {"name": TERMINAL_NAME, "lon": MASTI[0], "lat": MASTI[1]}},
            "pax_today": sum(f["pax"] for f in flights if f["landed"]) + sum(b["pax"] for b in buses if b["arrived"]),
            "source": "Sefer listesi TEMSİLİ. Gerçekte DHMİ uçuş bilgi sistemi ve terminal işletmesinin peron sistemi"}


@router.get("/arrivals")
def arrivals(me: Identity = Ident):
    out = arrivals_at(datetime.now(TR))
    if air.ENABLED:       # airports have their own section with live data (/portal/airports)
        return out
    return merge_live_flights(out, X.aircraft(), X.airport_arrivals())


def merge_live_flights(out: dict, sky: dict, real: dict) -> dict:
    """OpenSky'dan gelen gerçek veri varsa temsili uçuş listesinin yerine geçer; havalimanına yaklaşan uçaklar habere düşer."""
    out["flights_live"] = False
    if real["items"]:
        out["flights"] = [{"id": f"R{i}", "airline": f["callsign"][:3], "from": f["from_icao"] or "?",
                           "planned": "", "eta": datetime.fromisoformat(f["arrived_at"]).astimezone(TR).strftime("%H:%M"),
                           "delay_min": 0, "pax": None, "status": "İndi", "landed": True, "callsign": f["callsign"]}
                          for i, f in enumerate(real["items"][:20])]
        out["flights_live"] = True
    if not sky["mock"]:
        for a in sky["items"]:
            if a.get("approach"):
                out["news"].insert(0, {"t": datetime.now(TR).strftime("%H:%M"), "kind": "ucak", "sort": 9999, "live": True,
                                       "text": f"{a['callsign']} {a['approach']} (canlı, ADS-B).",
                                       "sub": f"İrtifa {a['alt_m']} m · {a['speed_kmh']} km/sa · OpenSky"})
    out["live_status"] = {"aircraft": sky["status"], "arrivals": real["status"]}
    if out["flights_live"]:
        out["source"] = "Uçuşlar: OpenSky Network (gerçek, birkaç saat gecikmeli). Otobüs seferleri TEMSİLİ."
    return out
