"""Nüfus ve sosyal modül: mahalle düzeyinde yaş-cinsiyet yapısı, engelli, bakıma muhtaç, yalnız yaşayan yaşlı,
memnuniyet; bunlardan kural tabanlı çıkarımlar; KVKK uyumlu kişi düzeyi erişim.

KVKK kuralları:
- Varsayılan görünüm toplulaştırılmıştır. 10 kişinin altındaki sayılar gizlenir (None + "<10").
- Kişi düzeyi kayıtlar özel nitelikli veridir. Yalnız "sosyal" rolü, bir amaç seçerek açar; açılış denetim
  zincirine yazılır, 15 dakika sonra kendiliğinden kapanır. Tablo uygulama rolüne kapalıdır; okuma yalnız izin
  denetleyen veritabanı fonksiyonuyla olur.
- Ziyaret görevinde tam ad ve adres yalnız atanan ekibin telefonuna gider.
"""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Path
from pydantic import BaseModel

from .. import audit
from .common import Ident, Identity, tenant_tx
from .complaints import ComplaintIn, create

router = APIRouter(prefix="/api/v1/social", tags=["social"])
UuidStr = Annotated[str, Path(pattern=r"^[0-9a-fA-F-]{36}$")]

K_MIN = 10
AGE_BANDS = ["0-14", "15-24", "25-44", "45-64", "65-79", "80+"]
PURPOSES = ["Kış ziyareti planı", "Afet tahliye desteği listesi", "Evde bakım ve sağlık takibi",
            "Sosyal yardım başvurusu incelemesi"]
METRICS = {  # kod: (ad, birim)
    "elderly_pct": ("65 yaş üstü", "%"), "child_pct": ("Çocuk nüfus (0-14)", "%"), "disabled_pct": ("Engelli nüfus", "%"),
    "care_dependent": ("Bakıma muhtaç", "kişi"), "elderly_alone": ("Yalnız yaşayan 65+", "kişi"),
    "satisfaction": ("Yaşam memnuniyeti", "/100"),
}


def suppress(v):
    """10 kişinin altındaki gruplar gösterilmez (yeniden kimliklendirme riskine karşı)."""
    return None if v is None or 0 < v < K_MIN else v


def _rows(c, nb: str | None):
    return c.execute("""
        SELECT n.id, n.name, n.tenant_id, n.population, s.disabled, s.severe_disabled, s.care_dependent, s.elderly_alone,
               s.satisfaction, s.satisfaction_n, s.nearest_health_km, s.nearest_park_km, s.worship_1km, s.parks_800m, s.is_mock,
               (SELECT sum(male+female) FROM nb_demography d WHERE d.neighborhood_id=n.id AND age_band IN ('65-79','80+')) AS elderly,
               (SELECT sum(male+female) FROM nb_demography d WHERE d.neighborhood_id=n.id AND age_band='0-14') AS children,
               (SELECT round(avg(CASE WHEN risk_class='D' THEN 1 ELSE 0 END)::numeric, 3) FROM building b
                  WHERE b.neighborhood_id=n.id) AS high_risk_share,
               (SELECT count(*) FROM complaint k WHERE k.neighborhood_id=n.id AND k.created_at > now() - interval '7 days') AS complaints_7d
        FROM neighborhood n JOIN nb_social s ON s.neighborhood_id = n.id
        WHERE n.population > 0 AND (%(nb)s::text IS NULL OR n.id = %(nb)s)""", {"nb": nb}).fetchall()


def _metric(r) -> dict:
    p = r["population"] or 1
    return {"elderly_pct": round(100 * (r["elderly"] or 0) / p, 1), "child_pct": round(100 * (r["children"] or 0) / p, 1),
            "disabled_pct": round(100 * r["disabled"] / p, 1), "care_dependent": r["care_dependent"],
            "elderly_alone": r["elderly_alone"], "satisfaction": r["satisfaction"]}


@router.get("/overview")
def overview(neighborhood: str | None = Query(None), me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = _rows(c, neighborhood)
        if neighborhood and not rows:
            raise HTTPException(404, "Mahalle bulunamadı ya da bu kiracıya kapalı")
        pyr = c.execute("""SELECT age_band, sum(male)::int AS male, sum(female)::int AS female FROM nb_demography
                           WHERE %(nb)s::text IS NULL OR neighborhood_id = %(nb)s GROUP BY 1""", {"nb": neighborhood}).fetchall()
    pop = sum(r["population"] for r in rows) or 1
    by = {p["age_band"]: p for p in pyr}
    pyramid = [{"band": b, "male": suppress(by[b]["male"]), "female": suppress(by[b]["female"]),
                "male_pct": round(100 * by[b]["male"] / pop, 2), "female_pct": round(100 * by[b]["female"] / pop, 2)}
               for b in AGE_BANDS if b in by]
    tot = lambda k: sum(r[k] or 0 for r in rows)  # noqa: E731
    sat_n = tot("satisfaction_n") or 1
    kpis = {
        "population": pop, "female_pct": round(100 * sum(p["female"] for p in pyr) / pop, 1),
        "elderly_pct": round(100 * tot("elderly") / pop, 1),
        "over80_pct": round(100 * by.get("80+", {"male": 0, "female": 0})["male"] / pop
                            + 100 * by.get("80+", {"male": 0, "female": 0})["female"] / pop, 1),
        "disabled": suppress(tot("disabled")), "disabled_pct": round(100 * tot("disabled") / pop, 1),
        "care_dependent": suppress(tot("care_dependent")), "elderly_alone": suppress(tot("elderly_alone")),
        "satisfaction": round(sum((r["satisfaction"] or 0) * (r["satisfaction_n"] or 0) for r in rows) / sat_n, 1),
        "satisfaction_n": tot("satisfaction_n"),
    }
    per_nb = [{"id": r["id"], "name": r["name"], "tenant_id": r["tenant_id"], "population": r["population"],
               **{k: (suppress(v) if METRICS[k][1] == "kişi" else v) for k, v in _metric(r).items()}} for r in rows]
    return {"kpis": kpis, "pyramid": pyramid, "neighborhoods": per_nb, "metrics": METRICS, "k_min": K_MIN,
            "purposes": PURPOSES, "is_mock": any(r["is_mock"] for r in rows)}


@router.get("/insights")
def insights(me: Identity = Ident):
    """Kural tabanlı çıkarımlar. Her çıkarım gerekçesini ve hangi verilere dayandığını söyler."""
    with tenant_tx(me.tenant) as c:
        rows = _rows(c, None)
    rows = [r for r in rows if "sanayi" not in r["name"].lower()]   # sanayi bölgeleri konut mahallesi değil
    if not rows:
        return []
    for r in rows:
        r.update(_metric(r))
    top = lambda f, n=3: sorted(rows, key=f, reverse=True)[:n]  # noqa: E731
    names = lambda L: ", ".join(r["name"] for r in L)  # noqa: E731
    out = []
    med = sorted(r["elderly_pct"] for r in rows)[len(rows) // 2]
    hs = top(lambda r: r["elderly_pct"] * min(r["nearest_health_km"] or 4, 4) if r["elderly_pct"] >= med else 0)
    out.append({"level": "warning", "module": "saha", "title": f"{names(hs)}: mobil sağlık ve evde sağlık ziyareti",
                "why": "65+ payı " + ", ".join(f"%{r['elderly_pct']}" for r in hs) + "; en yakın sağlık kuruluşu "
                       + ", ".join(f"{r['nearest_health_km']:.1f} km" for r in hs) + " (gerçek kurum konumlarından).",
                "neighborhoods": [r["id"] for r in hs]})
    al = top(lambda r: r["elderly_alone"])
    total_alone = sum(r["elderly_alone"] for r in rows)
    out.append({"level": "critical", "module": "uyari", "title": f"Kış: yalnız yaşayan {total_alone:,} yaşlıya ulaşma planı".replace(",", "."),
                "why": f"En çok {names(al)}. Ziyaret sırası buzlanma ve doğalgaz kesintisi olan sokaklardan başlamalı.",
                "neighborhoods": [r["id"] for r in al]})
    ev_n = lambda r: r["care_dependent"] + r["severe_disabled"]  # noqa: E731
    ev = top(lambda r: ev_n(r) * (0.5 + float(r["high_risk_share"] or 0)))
    out.append({"level": "warning", "module": "afet",
                "title": f"Deprem tahliyesinde araç desteği gerekecek yaklaşık {sum(ev_n(r) for r in rows):,} kişi".replace(",", "."),
                "why": f"{names(ev)}: bakıma muhtaç ve ağır engelli sayısı yüksek, yüksek riskli (D) bina payı "
                       + ", ".join(f"%{100 * float(r['high_risk_share'] or 0):.0f}" for r in ev) + ".",
                "neighborhoods": [r["id"] for r in ev]})
    lm = top(lambda r: (100 - (r["satisfaction"] or 60)) + r["complaints_7d"] * 2)
    out.append({"level": "info", "module": "complaints", "title": f"{names(lm)}: memnuniyet düşük, şikâyet yoğun",
                "why": "Memnuniyet " + ", ".join(f"{r['satisfaction']:.0f}" for r in lm) + "/100; son 7 günde "
                       + ", ".join(str(r["complaints_7d"]) for r in lm) + " şikâyet. Muhtarla saha ziyareti ve kısa anket önerilir.",
                "neighborhoods": [r["id"] for r in lm]})
    pk = top(lambda r: r["child_pct"] * (0.3 if r["parks_800m"] else 1) * r["population"] / 1000)
    out.append({"level": "info", "module": "social", "title": f"{names(pk)}: çocuk nüfusu yüksek, yürüme mesafesinde park az",
                "why": "0-14 payı " + ", ".join(f"%{r['child_pct']:.0f}" for r in pk) + "; 800 m içinde "
                       + ", ".join(str(r["parks_800m"]) for r in pk) + " park. Yeni oyun alanı yatırımında öncelik.",
                "neighborhoods": [r["id"] for r in pk]})
    ib = top(lambda r: r["worship_1km"] * (1 if (r["nearest_park_km"] or 0) > 1 else 0.4))
    out.append({"level": "info", "module": "emergency", "title": "İbadethaneler afet ve kışta dayanışma noktası olabilir",
                "why": f"{names(ib)} çevresinde 1 km içinde " + ", ".join(str(r["worship_1km"]) for r in ib)
                       + " cami veya cemevi var, açık alan daha uzak. Isınma, dağıtım ve duyuru noktası için müftülük ve "
                         "cemevi yönetimleriyle protokol önerilir.",
                "neighborhoods": [r["id"] for r in ib]})
    return out


class AccessIn(BaseModel):
    neighborhood_id: str
    purpose: str


def _need_social(me: Identity):
    if me.role != "sosyal":
        raise HTTPException(403, "Kişi düzeyi kayıtlar yalnız Sosyal hizmetler uzmanı rolüne açık")


@router.post("/access")
def open_access(body: AccessIn, me: Identity = Ident):
    _need_social(me)
    if body.purpose not in PURPOSES:
        raise HTTPException(422, "Erişim amacı listeden seçilmeli")
    with tenant_tx(me.tenant) as c:
        if not c.execute("SELECT 1 FROM nb_social WHERE neighborhood_id=%s", (body.neighborhood_id,)).fetchone():
            raise HTTPException(404, "Mahalle bulunamadı ya da bu kiracıya kapalı")
        a = c.execute("""INSERT INTO sensitive_access (actor, role, tenant_id, neighborhood_id, purpose)
                         VALUES (%s,%s,%s,%s,%s) RETURNING id, expires_at""",
                      (me.user, me.role, me.tenant, body.neighborhood_id, body.purpose)).fetchone()
        audit.append(c, me.user, me.tenant, "sensitive.open",
                     {"access": str(a["id"]), "neighborhood": body.neighborhood_id, "purpose": body.purpose})
    return {"access_id": str(a["id"]), "expires_at": a["expires_at"]}


@router.get("/access/{aid}/persons")
def persons(aid: UuidStr, me: Identity = Ident):
    _need_social(me)
    with tenant_tx(me.tenant) as c:
        a = c.execute("SELECT purpose, expires_at, closed_at FROM sensitive_access WHERE id=%s AND actor=%s",
                      (aid, me.user)).fetchone()
        if not a or a["closed_at"]:
            raise HTTPException(403, "Erişim kapalı")
        rows = c.execute("SELECT * FROM social_persons(%s,%s)", (aid, me.user)).fetchall()
        if not rows and c.execute("SELECT now() > %s AS x", (a["expires_at"],)).fetchone()["x"]:
            raise HTTPException(403, "Erişim süresi doldu (15 dakika). Yeniden amaç seçerek açın.")
        audit.append(c, me.user, me.tenant, "sensitive.read", {"access": aid, "count": len(rows)})
    return {"purpose": a["purpose"], "expires_at": a["expires_at"], "persons": rows, "synthetic": True}


@router.post("/access/{aid}/close")
def close_access(aid: UuidStr, me: Identity = Ident):
    _need_social(me)
    with tenant_tx(me.tenant) as c:
        c.execute("UPDATE sensitive_access SET closed_at=now() WHERE id=%s AND actor=%s AND closed_at IS NULL", (aid, me.user))
        audit.append(c, me.user, me.tenant, "sensitive.close", {"access": aid})
    return {"closed": True}


class VisitIn(BaseModel):
    person_id: str


@router.post("/access/{aid}/visit")
def visit(aid: UuidStr, body: VisitIn, me: Identity = Ident):
    """Ziyaret görevi: sosyal hizmet ekibine iş olarak düşer. Panoda maskeli görünür; tam bilgi yalnız atanan ekipte."""
    _need_social(me)
    with tenant_tx(me.tenant) as c:
        p = c.execute("SELECT * FROM social_person_point(%s,%s,%s)", (aid, me.user, body.person_id)).fetchone()
        if not p:
            raise HTTPException(403, "Erişim kapalı ya da kayıt bu mahallede değil")
        purpose = c.execute("SELECT purpose FROM sensitive_access WHERE id=%s", (aid,)).fetchone()["purpose"]
        cin = ComplaintIn(channel="sosyal_hizmet", category="sosyal_ziyaret", lon=p["lon"], lat=p["lat"], priority=2,
                          description=f"Sosyal hizmet ziyareti ({purpose}), kayıt {body.person_id}. Kişi bilgisi yalnız atanan ekipte.")
        r = create(c, cin, me.user, owner=me.tenant, social_person_id=body.person_id, auto_assign=True)
        audit.append(c, me.user, me.tenant, "sensitive.visit", {"access": aid, "person": body.person_id, "complaint": r["id"]})
    return r
