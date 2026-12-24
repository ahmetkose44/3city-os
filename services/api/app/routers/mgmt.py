"""Yönetim 360°: bütçe ve harcama denetimi, ihale ve yüklenici performansı, imar ve yapı denetimi, vatandaş
memnuniyeti, araç filosu ve yakıt, başkanlık karar destek asistanı.

Bütçe, ihale ve imar verileri TEMSİLİDİR (e-Belediye, EKAP, YDS entegrasyonu bekleniyor). Memnuniyet ve filo,
sistemdeki gerçek tablolardan (şikâyet, sosyal medya, mahalle anketi, araç takibi) hesaplanır.
Asistan: ANTHROPIC_API_KEY tanımlıysa Claude ile yanıt verir; değilse kural tabanlı brifing üretir. Asistan veri
değiştirmez, işlem yapmaz; yalnız okur ve önerir.
"""
import json
import logging
import os
from datetime import datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from .. import audit, city, demo
from .city import TR, arrivals_at, ops
from .common import Ident, Identity, tenant_tx

router = APIRouter(prefix="/api/v1/mgmt", tags=["management-360"])
log = logging.getLogger("mgmt")

BUDGET = [("Fen İşleri", 2450, 0.93), ("Destek ve Personel", 1900, 0.95), ("Temizlik İşleri", 820, 0.97),
          ("Ulaşım Hizmetleri", 690, 0.88), ("Park ve Bahçeler", 410, 0.81), ("İtfaiye", 380, 0.9),
          ("Sosyal Hizmetler", 360, 1.04), ("Kültür ve Sosyal İşler", 210, 0.76), ("Zabıta", 140, 0.92),
          ("İmar ve Şehircilik", 120, 0.71)]  # birim, ödenek M TL, harcama oranı
BUDGET_RULES = [
    ("crit", "Parçalı alım şüphesi", "Park ve Bahçeler: aynı tedarikçiden 10 günde 6 fatura, her biri doğrudan temin "
     "sınırının hemen altında", "Fatura toplamı tek ihale gerektiriyor olabilir"),
    ("warn", "Birim fiyat sapması", "Fen İşleri bitüm alımı piyasa ortalamasının %18 üstünde", "Son 6 ayın 4 alımıyla karşılaştırıldı"),
    ("warn", "Mükerrer fatura", "Temizlik İşleri: aynı fatura numarası iki kez ödeme listesinde", "İkinci ödeme durduruldu, onay bekliyor"),
    ("info", "Yıl sonu harcama yığılması", "Kültür ve Sosyal İşler: Aralık harcaması aylık ortalamanın 2,7 katı",
     "Ödenek kullanımı için acele alım riski"),
]
CONTRACTS = [  # iş, yüklenici (anonim), bedel M TL, zaman ilerlemesi, fiziki ilerleme, keşif artışı %, İSG olayı
    ("Kuzey kuşak yolu 2. etap", "Yüklenici A", 486, 0.72, 0.61, 8, 1), ("Yeni hizmet binası", "Yüklenici B", 312, 0.55, 0.58, -3, 0),
    ("Yeşilyurt kapalı spor salonu", "Yüklenici C", 148, 0.9, 0.74, 22, 2),
    ("İçme suyu hat yenileme 3. bölge", "Yüklenici D", 265, 0.48, 0.52, 0, 0),
    ("Kent meydanı düzenlemesi", "Yüklenici E", 190, 0.81, 0.83, 4, 0),
    ("Battalgazi kreş ve gençlik merkezi", "Yüklenici F", 96, 0.66, 0.44, 31, 1),
    ("Akıllı kavşak sistemi (24 kavşak)", "Yüklenici G", 58, 0.4, 0.42, -6, 0),
    ("Atık su arıtma kapasite artışı", "Yüklenici H", 540, 0.35, 0.29, 12, 0),
]
TENDER_STAGES = ["Planlandı", "İlan edildi", "Teklifler açıldı", "Değerlendirmede", "Kesinleşen karar", "Sözleşme imzalandı"]
TENDERS = [  # İKN, iş, birim, tür, usul, yaklaşık maliyet M TL, aşama, teklif sayısı, en düşük teklif M TL, ilan, teklif, sözleşme (TEMSİLİ)
    ("2026/1184", "Kış dönemi yol tuzu alımı (8.000 ton)", "Fen İşleri", "Mal alımı", "Açık ihale", 46, 5, 6, 39.8, "15 Eki", "02 Kas", "20 Kas"),
    ("2026/1201", "Battalgazi kreş ve gençlik merkezi ek işleri", "Battalgazi Fen İşleri", "Yapım", "Açık ihale", 28, 3, 4, 26.1, "21 Kas", "10 Ara", None),
    ("2026/1215", "Akıllı durak ve yolcu bilgi ekranı (120 adet)", "Ulaşım Hizmetleri", "Mal alımı", "Açık ihale", 34, 2, 2, 33.9, "25 Kas", "12 Ara", None),
    ("2026/1222", "Su sayacı yenileme (25.000 adet, MASKİ)", "MASKİ", "Mal alımı", "Açık ihale", 61, 1, None, None, "01 Ara", "24 Ara", None),
    ("2026/1230", "Asfalt plenti yıllık bakım", "Fen İşleri", "Hizmet alımı", "Pazarlık (21/b)", 12, 4, 3, 9.4, "28 Kas", "08 Ara", None),
    ("2026/1236", "Kent geneli LED aydınlatma dönüşümü 1. etap", "Fen İşleri", "Yapım", "Açık ihale", 88, 1, None, None, "05 Ara", "06 Oca", None),
    ("2027/0012", "Çöp toplama araçları kiralama (24 araç)", "Temizlik İşleri", "Hizmet alımı", "Açık ihale", 74, 0, None, None, "Oca (plan)", None, None),
    ("2027/0019", "Deprem sonrası okul güçlendirme projeleri", "Destek Hizmetleri", "Danışmanlık", "Belli istekliler", 18, 0, None, None, "Şub (plan)", None, None),
]


def tender_risks(est: float, bids: int | None, low: float | None, method: str) -> list[str]:
    """Rekabet ve fiyat riskleri (kural tabanlı; EKAP verisiyle çalışır)."""
    r = []
    if bids is not None and bids <= 2:
        r.append("2 veya daha az teklif: rekabet zayıf")
    if low and low / est > 0.97:
        r.append(f"en düşük teklif yaklaşık maliyete çok yakın (%{100 * low / est:.0f})")
    if low and low / est < 0.6:
        r.append("aşırı düşük teklif: açıklama istenmeli")
    if "pazarlık" in method.lower():
        r.append("pazarlık usulü: gerekçe belgesi kontrol edilmeli")
    return r


PERMIT_FUNNEL = [("Başvuru", 64), ("Ön inceleme", 41), ("Eksik evrak", 23), ("Teknik onay", 37), ("Ruhsat (bu yıl)", 212),
                 ("İskân (bu yıl)", 148)]
FLEET_SPECS = {"hizmet": ("Hizmet aracı", 26, 180), "zabita": ("Zabıta aracı", 11, 90), "itfaiye": ("İtfaiye aracı", 38, 140),
               "tuzlama": ("Tuzlama ve kar aracı", 42, 220), "bus": ("Otobüs", 34, 210), "tram": ("Trambüs", 0, 210)}
DIESEL_TL_L, CO2_KG_L = 44, 2.68
SUGGESTED = ["Bugünün başkanlık brifingini hazırla: kritik olaylar, şikâyetler, su, trafik ve hava. En önemlisi başta.",
             "Bu hafta karar vermem gereken en önemli 5 konu ne? Her biri için önerini ve gerekçeni yaz.",
             "Önümüzdeki 3 gece için kış operasyonu hazır mı? Tuz stoku, araçlar ve riskli mahalleler.",
             "Hangi mahallede vatandaş memnuniyeti düşüyor ve neden?"]


def contract_score(time_pct: float, phys_pct: float, overrun: float, isg: int) -> int:
    return round(min(100, max(0, 100 * phys_pct / time_pct - max(0, overrun) * 0.8 - isg * 6)))


@router.get("/budget")
def budget(me: Identity = Ident):
    tot = sum(b[1] for b in BUDGET)
    spent = sum(b[1] * b[2] for b in BUDGET)
    return {"units": [{"name": n, "budget_m_tl": a, "spent_ratio": r} for n, a, r in BUDGET], "total_m_tl": tot,
            "spent_pct": round(100 * spent / tot, 1), "expected_pct": 95.5,
            "alerts": [{"level": s, "title": t, "text": m, "detail": d} for s, t, m, d in BUDGET_RULES],
            "over_budget": [n for n, _, r in BUDGET if r > 1], "mock": True,
            "source": "e-Belediye muhasebe (ödenek, ödeme emri), e-Fatura. Kurallar: parçalı alım, birim fiyat sapması, "
                      "mükerrer ödeme, yıl sonu yığılması, tedarikçi yoğunlaşması"}


@router.get("/tenders")
def tenders(me: Identity = Ident):
    rows = [{"name": n, "contractor": y, "value_m_tl": b, "time_pct": tp, "physical_pct": pp, "overrun_pct": ov, "isg": isg,
             "spi": round(pp / tp, 2), "score": contract_score(tp, pp, ov, isg)} for n, y, b, tp, pp, ov, isg in CONTRACTS]
    rows.sort(key=lambda r: r["score"])
    pipe = [{"ikn": k, "name": n, "unit": u, "type": t, "method": y, "estimate_m_tl": e, "stage": st, "stage_name": TENDER_STAGES[st],
             "bids": b, "lowest_m_tl": lo, "announced": a1, "bid_date": a2, "contract_date": a3, "risks": tender_risks(e, b, lo, y)}
            for k, n, u, t, y, e, st, b, lo, a1, a2, a3 in TENDERS]
    with_bids = [p for p in pipe if p["bids"] is not None]
    pipeline = {"stages": TENDER_STAGES, "tenders": pipe, "total_m_tl": sum(p["estimate_m_tl"] for p in pipe),
                "in_progress": sum(1 <= p["stage"] < 5 for p in pipe), "risky": sum(bool(p["risks"]) for p in pipe),
                "avg_bids": round(sum(p["bids"] for p in with_bids) / max(1, len(with_bids)), 1),
                "source": "EKAP (ilan, teklif, sonuç) ve belediyenin ihale birimi kayıtları. İhaleler TEMSİLİ. Sözleşme "
                          "imzalanan iş yüklenici performans tablosuna geçer."}
    return {"pipeline": pipeline, "contracts": rows, "total_m_tl": sum(r["value_m_tl"] for r in rows), "behind": sum(r["spi"] < 0.9 for r in rows),
            "overrun_10": sum(r["overrun_pct"] > 10 for r in rows), "isg_total": sum(r["isg"] for r in rows), "mock": True,
            "method": "Puan = 100 × fiziki/zaman − keşif artışı × 0,8 − İSG olayı × 6. Kaynak: EKAP, hakediş, yapı denetim raporları"}


@router.get("/zoning")
def zoning(me: Identity = Ident):
    """Kaçak yapı şüphesi: gerçek bina izleri üzerinde TEMSİLİ işaretleme (gerçekte uydu/drone değişim tespiti)."""
    with tenant_tx(me.tenant) as c:
        b = c.execute("""SELECT b.id, n.name AS nb, ST_X(ST_Centroid(b.geom)) AS lon, ST_Y(ST_Centroid(b.geom)) AS lat
                         FROM building b JOIN neighborhood n ON n.id=b.neighborhood_id
                         WHERE b.risk_class IN ('C','D') ORDER BY md5(b.id::text) LIMIT 5""").fetchall()
    kinds = ["Ruhsatsız ek kat", "Bina izi büyümüş (ruhsat dışı genişleme)", "Çatı katı kapatılmış", "Bahçeye yapı eklenmiş",
             "Ruhsatsız yeni yapı"]
    return {"funnel": [{"stage": s, "count": n} for s, n in PERMIT_FUNNEL],
            "longest_wait": "Eksik evrak aşaması, ortalama 11 gün. Öneri: başvuruda otomatik evrak kontrolü.",
            "suspects": [{"id": f"IMR-{i + 1}", "title": f"{kinds[i]} · {r['nb']}", "level": "crit" if i % 2 == 0 else "warn",
                          "lon": r["lon"], "lat": r["lat"]} for i, r in enumerate(b)], "mock": True,
            "source": "e-Belediye ruhsat modülü, Yapı Denetim Sistemi (YDS), MAKS ve tapu, uydu ve drone değişim tespiti"}


@router.get("/satisfaction")
def satisfaction(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        nb = c.execute("""SELECT n.name, round(s.satisfaction::numeric, 1)::float AS satisfaction, n.population FROM neighborhood n JOIN nb_social s ON s.neighborhood_id=n.id
                          WHERE n.population > 0 AND s.satisfaction IS NOT NULL""").fetchall()
        med = c.execute("""SELECT count(*) AS n, count(*) FILTER (WHERE sentiment > 0.15) AS pos,
                                  count(*) FILTER (WHERE sentiment < -0.15) AS neg FROM media_post
                           WHERE published_at > now() - interval '7 days'""").fetchone()
        cat = c.execute("""SELECT category, count(*) AS n,
                                  (100.0 * count(*) FILTER (WHERE resolved_at <= sla_due) / nullif(count(*),0))::float AS ok
                           FROM complaint WHERE resolved_at > now() - interval '30 days' GROUP BY 1""").fetchall()
    pop = sum(r["population"] for r in nb) or 1
    survey = sum(r["satisfaction"] * r["population"] for r in nb) / pop
    m_n = med["n"] or 0
    social = 100 * (med["pos"] + 0.5 * (m_n - med["pos"] - med["neg"])) / m_n if m_n else 50
    sla_ok = sum(r["ok"] * r["n"] for r in cat if r["ok"] is not None) / max(1, sum(r["n"] for r in cat if r["ok"] is not None))
    post_job = 2.2 + 2.6 * sla_ok / 100 if cat else 3.8  # iş sonrası SMS anketi (TEMSİLİ ilişki: hedefte kapanan iş → yüksek puan)
    index = round(0.4 * post_job / 5 * 100 + 0.4 * survey + 0.2 * social)
    low = sorted(nb, key=lambda r: r["satisfaction"])[:5]
    return {"index": index, "post_job_5": round(post_job, 1), "survey_100": round(survey, 1), "social_pos_pct": round(social, 1),
            "media_posts_7d": m_n, "lowest_neighborhoods": [{"name": r["name"], "satisfaction": r["satisfaction"]} for r in low],
            "trend_12w": [round(index - 6 + i * 0.5 + (i % 3 - 1) * 1.6, 1) for i in range(12)],
            "method": "Endeks = 0,4 iş sonrası anket + 0,4 mahalle anketi + 0,2 sosyal medya duygu. İş sonrası anket TEMSİLİ"}


@router.get("/fleet-fuel")
def fleet_fuel(me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""SELECT kind, count(*) AS n, round(avg(km_today)::numeric,1) AS km, round(avg(fuel_pct)::numeric) AS fuel,
                                   count(*) FILTER (WHERE fuel_pct < 20) AS low FROM vehicle GROUP BY 1""").fetchall()
        sample = [r["plate"] for r in c.execute("SELECT plate FROM vehicle WHERE kind IN ('hizmet','zabita') ORDER BY id LIMIT 3").fetchall()]
    types, litres = [], 0.0
    for r in rows:
        name, l100, day_km = FLEET_SPECS.get(r["kind"], (r["kind"], 20, 100))
        l_day = r["n"] * l100 * day_km / 100
        litres += l_day
        types.append({"kind": r["kind"], "name": name, "count": r["n"], "l_per_100km": l100, "day_km": day_km,
                      "fuel_l_day": round(l_day), "km_today_avg": float(r["km"]), "fuel_pct_avg": r["fuel"], "low_fuel": r["low"]})
    sample += ["—"] * (3 - len(sample))
    alerts = [{"level": "crit", "title": "Depo kapasitesini aşan yakıt alımı", "text": f"{sample[0]} · 210 L alım, depo 180 L"},
              {"level": "warn", "title": "Mesai dışı kullanım", "text": f"{sample[1]} · Pazar 02:14–03:40, 38 km"},
              {"level": "warn", "title": "Uzun rölanti", "text": f"{sample[2]} · bugün 3,1 saat motor çalışır halde bekleme"},
              {"level": "info", "title": "Bakımı geçen araç", "text": "7 araç periyodik bakım tarihini geçti"}]
    return {"types": types, "vehicles": sum(t["count"] for t in types), "fuel_l_day": round(litres),
            "fuel_tl_day": round(litres * DIESEL_TL_L), "co2_t_day": round(litres * CO2_KG_L / 1000, 1), "alerts": alerts,
            "advice": "Çöp toplama rotalarının konteyner doluluk verisiyle optimize edilmesi tipik olarak %10–15 km ve yakıt tasarrufu sağlar.",
            "mock": True, "source": "Araç takip (GPS, CAN-bus), akaryakıt otomasyonu, bakım kayıtları. Tüketim katsayıları TEMSİLİ"}


# ---------- başkanlık karar destek asistanı ----------
class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    lang: Literal["tr", "en", "es"] | None = None      # ekrandaki dil; boşsa paketin dili


def city_snapshot(me: Identity) -> dict:
    with tenant_tx(me.tenant) as c:
        inc = c.execute("SELECT title, severity, state FROM incident WHERE state <> 'closed' ORDER BY severity DESC LIMIT 8").fetchall()
        cmp = c.execute("""SELECT count(*) FILTER (WHERE status NOT IN ('resolved','rejected')) AS open,
                                  count(*) FILTER (WHERE status NOT IN ('resolved','rejected') AND sla_due < now()) AS late,
                                  count(*) FILTER (WHERE created_at > now() - interval '24 hours') AS new_24h FROM complaint""").fetchone()
        top = c.execute("""SELECT category, count(*) AS n FROM complaint WHERE created_at > now() - interval '7 days'
                           GROUP BY 1 ORDER BY 2 DESC LIMIT 3""").fetchall()
        low = c.execute("""SELECT n.name, round(s.satisfaction::numeric, 1)::float AS satisfaction FROM nb_social s JOIN neighborhood n ON n.id=s.neighborhood_id
                           WHERE n.population > 0 ORDER BY s.satisfaction LIMIT 3""").fetchall()
        media = c.execute("""SELECT count(*) AS n, count(*) FILTER (WHERE sentiment < -0.15) AS neg FROM media_post
                             WHERE published_at > now() - interval '24 hours'""").fetchone()
    o = ops(me)
    arr = arrivals_at(datetime.now(TR))
    return {
        "olaylar": [dict(r) for r in inc], "sikayet": dict(cmp), "sikayet_en_cok_7g": [dict(r) for r in top],
        "su_depolari": [{"ad": t["name"], "doluluk_pct": t["level_pct"], "yeter_saat": t["autonomy_h"]} for t in o["tanks"]],
        "kis": {"tuz_stok_t": o["winter"]["stock_t"], "kac_gece_yeter": o["winter"]["nights_left"],
                "tuzlama_yolda": o["winter"]["trucks_active"], "tuzlama_toplam": len(o["winter"]["trucks"]),
                "buzlanma": o["winter"]["frost"]},
        "yol": {"acil_tamirat": [f"{w['work']} · {w['road_name']}" for w in o["works"]["urgent"]],
                "kazi_cakismasi": [c["text"] for c in o["works"]["conflicts"]]},
        "memnuniyet_en_dusuk": [dict(r) for r in low], "medya_24s": dict(media),
        "butce_uyarilari": [f"{t}: {m}" for s, t, m, _ in BUDGET_RULES if s != "info"],
        "ihale_en_dusuk": [f"{r['name']} ({r['contractor']}) puan {r['score']}" for r in tenders(me)["contracts"][:3]],
        "ihale_riskleri": [f"{t[0]} {t[1]} ({TENDER_STAGES[t[6]]}): " + "; ".join(tender_risks(t[5], t[7], t[8], t[4]))
                           for t in TENDERS if tender_risks(t[5], t[7], t[8], t[4])],
        "gelisler": {"bugun_gelen_yolcu": arr["pax_today"], "son_haber": arr["news"][:3]},
        "not": "Sensör, sefer, bütçe ve ihale değerleri TEMSİLİ; binalar ve sınırlar gerçek.",
    }


SYSTEM = ("Sen 3City OS'ta Malatya belediye başkanına destek veren karar asistanısın. Yalnız verilen JSON şehir "
          "özetine dayan; özette olmayan sayı uydurma, bilmediğini söyle. Türkçe, sade ve kısa yaz: önce en önemli "
          "madde, sonra öneri ve gerekçe. Veri TEMSİLİ olan yerleri belirt. Hiçbir işlemi kendin yapamazsın; öneri "
          "sunarsın, uygulama kararı ve onayı insandadır.")

demo.apply("routers.mgmt", globals())


def rule_brief(snap: dict) -> str:
    s, k = snap["sikayet"], snap["kis"]
    lines = []
    if snap["olaylar"]:
        lines.append("Açık olaylar: " + "; ".join(f"{o['title']} (şiddet {o['severity']})" for o in snap["olaylar"][:4]) + ".")
    lines.append(f"Şikâyet: {s['open']} açık, {s['late']} tanesi hedef süreyi aştı, son 24 saatte {s['new_24h']} yeni.")
    low_t = [t for t in snap["su_depolari"] if t["doluluk_pct"] < 40]
    lines.append("Su depoları: " + (", ".join(f"{t['ad']} %{t['doluluk_pct']:.0f}" for t in low_t) + " düşük."
                                     if low_t else "tüm depolar %40 üstünde."))
    lines.append(f"Kış: tuz stoku {k['tuz_stok_t']} ton, bu hızla {k['kac_gece_yeter']:.0f} gece yeter; "
                 f"{k['tuzlama_yolda']}/{k['tuzlama_toplam']} tuzlama aracı yolda.")
    if snap["yol"]["acil_tamirat"]:
        lines.append("Acil yol işleri: " + "; ".join(snap["yol"]["acil_tamirat"]) + ".")
    if snap["yol"]["kazi_cakismasi"]:
        lines.append("Kazı çakışması: " + snap["yol"]["kazi_cakismasi"][0])
    if snap["memnuniyet_en_dusuk"]:
        lines.append("Memnuniyeti en düşük mahalleler: " + ", ".join(f"{m['name']} ({m['satisfaction']})"
                                                                    for m in snap["memnuniyet_en_dusuk"]) + ".")
    lines.append("Bütçe uyarıları: " + " | ".join(snap["butce_uyarilari"][:2]))
    return "\n".join("• " + x for x in lines) + "\n\n(Kural tabanlı özet. Canlı yapay zekâ için ANTHROPIC_API_KEY tanımlanmalı.)"


ANSWER_IN = {"tr": "Yanıtı Türkçe yaz.", "en": "Write the answer in English.",
             "es": "Write the whole answer in Spanish, in the natural style used in the United States. Keep official names as they are."}


def ask_claude(question: str, snap: dict, lang: str) -> str | None:
    """Claude API (resmî anthropic SDK). Anahtar yoksa None döner ve kural tabanlı özet kullanılır."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    try:
        import anthropic
        client = anthropic.Anthropic()
        msg = client.beta.messages.create(
            model=os.environ.get("ASSISTANT_MODEL", "claude-opus-5-5"),
            max_tokens=4000,
            system=f"{SYSTEM}\n\n{ANSWER_IN[lang]}",
            messages=[{"role": "user", "content": f"Şehir özeti (JSON):\n{json.dumps(snap, ensure_ascii=False, default=str)}"
                                                  f"\n\nSoru: {question}"}],
            thinking={"type": "adaptive"},
            output_config={"effort": "medium"},
            # Güvenlik sınıflandırıcısı reddederse sunucu tarafında uygun yedek modele geçilir (beta)
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        if msg.stop_reason == "refusal":
            return "Asistan bu soruyu yanıtlamadı. Soruyu farklı ifade etmeyi deneyin."
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip() or None
    except Exception as e:  # ağ, anahtar, kota: kural tabanlı özete düş
        log.warning("Claude çağrısı başarısız: %s", e)
        return None


@router.get("/assistant")
def assistant_info(me: Identity = Ident):
    return {"suggested": SUGGESTED, "live": bool(os.environ.get("ANTHROPIC_API_KEY")),
            "model": os.environ.get("ASSISTANT_MODEL", "claude-opus-5-5")}


@router.post("/assistant")
def assistant(body: AskIn, me: Identity = Ident):
    snap = city_snapshot(me)
    answer = ask_claude(body.question, snap, body.lang or city.LOCALE)
    live = answer is not None
    with tenant_tx(me.tenant) as c:
        audit.append(c, me.user, me.tenant, "assistant.ask", {"question": body.question[:300], "live": live})
    return {"answer": answer or rule_brief(snap), "live": live, "snapshot": snap}
