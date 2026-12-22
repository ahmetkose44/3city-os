"""Dış sistem kaydını (Open311 GeoReport v2 ServiceRequest) 3City OS şikâyet kaydına dönüştürür.

Open311 alanları: service_request_id, service_code, service_name, description, status (open|closed),
status_notes, requested_datetime, updated_datetime, address, lat, long.
3City uzantıları (isteğe bağlı): channel, priority (1-3), neighborhood / mahalle, citizen_ref.

Çağrı merkezi yazılımı kendi kategori kodlarını kullanıyorsa INTAKE_CODE_MAP ile eşlenir
("1201:su_ariza,1305:temizlik"). Kod tanınmazsa kategori metinden tahmin edilir.
"""
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from .. import city
from ..routers.complaints import CATEGORIES, CHANNELS

# Metinden kategori tahmini (kod eşlenemediğinde). Sıra önemli: ilk eşleşen kazanır.
KEYWORDS = [
    ("kanalizasyon", ["kanalizasyon", "rögar", "logar", "foseptik", "pis su", "atık su"]),
    ("su_ariza", ["su yok", "su kesinti", "susuz", "boru patla", "su borusu", "su akıyor", "basınç", "vana", "sayaç",
                  "içme suyu", "su arıza", "maski"]),
    ("aydinlatma", ["lamba", "aydınlatma", "direk", "karanlık", "elektrik"]),
    ("temizlik", ["çöp", "konteyner", "temizlik", "atık", "moloz", "pislik"]),
    ("yol_kaldirim", ["çukur", "asfalt", "kaldırım", "yol bozuk", "parke", "yama", "bordür"]),
    ("ulasim", ["otobüs", "durak", "sefer", "minibüs", "trambüs", "kart", "şoför"]),
    ("gurultu", ["gürültü", "müzik", "ses", "korna"]),
    ("zabita", ["işgal", "seyyar", "zabıta", "kaçak", "dilenci", "ruhsat"]),
    ("park", ["park", "salıncak", "ağaç", "çim", "bank", "yeşil alan", "budama"]),
]
URGENT = ["acil", "tehlike", "patladı", "taştı", "yangın", "çocuk", "çöktü", "kopuk kablo"]


def _norm(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def code_map() -> dict[str, str]:
    out = {}
    for pair in os.environ.get("INTAKE_CODE_MAP", "").split(","):
        if ":" in pair:
            k, v = pair.split(":", 1)
            if v.strip() in CATEGORIES:
                out[k.strip()] = v.strip()
    return out


def classify(text: str) -> str:
    t = _norm(text)
    for cat, words in KEYWORDS:
        if any(w in t for w in words):
            return cat
    return "diger"


def parse_ts(v) -> datetime | None:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


@dataclass
class Normalized:
    external_id: str
    channel: str
    category: str
    description: str
    priority: int
    status: str                    # received | resolved | rejected
    status_note: str | None
    lon: float | None
    lat: float | None
    address: str | None
    neighborhood: str | None
    citizen_ref: str | None
    created_at: datetime | None
    updated_at: datetime | None


class InvalidRequest(ValueError):
    pass


def normalize(sr: dict, source: str) -> Normalized:
    ext = str(sr.get("service_request_id") or sr.get("id") or "").strip()
    if not ext or len(ext) > 80:
        raise InvalidRequest("service_request_id eksik veya çok uzun")
    desc = str(sr.get("description") or "").strip()
    name = str(sr.get("service_name") or "").strip()
    text = (desc or name)[:1000]
    if len(text) < 3:
        raise InvalidRequest("description boş")
    code = str(sr.get("service_code") or "").strip()
    cat = code if code in CATEGORIES else code_map().get(code) or classify(f"{name} {desc}")
    channel = str(sr.get("channel") or source)
    if channel not in CHANNELS:
        channel = source if source in CHANNELS else "beyaz_masa"
    try:
        prio = int(sr.get("priority") or 0)
    except (TypeError, ValueError):
        prio = 0
    if prio not in (1, 2, 3):
        prio = 3 if any(w in _norm(text) for w in URGENT) else 2
    st = str(sr.get("status") or "open").lower()
    status = {"closed": "resolved", "resolved": "resolved", "rejected": "rejected", "cancelled": "rejected"}.get(st, "received")
    lon, lat = sr.get("long", sr.get("lon")), sr.get("lat")
    try:
        lon, lat = (float(lon), float(lat)) if lon not in (None, "") and lat not in (None, "") else (None, None)
    except (TypeError, ValueError):
        lon = lat = None
    if lon is not None and not (city.LON_MIN <= lon <= city.LON_MAX and city.LAT_MIN <= lat <= city.LAT_MAX):
        lon = lat = None
    nb = sr.get("neighborhood") or sr.get("mahalle")
    addr = sr.get("address") or sr.get("address_string")
    if not nb and addr:
        m = re.search(r"([A-Za-zÇĞİÖŞÜçğıöşü\. ]+?)\s+(?:Mah\.|Mahallesi|Mh\.)", str(addr))
        nb = m.group(1).strip() if m else None
    ref = sr.get("citizen_ref")
    return Normalized(
        external_id=ext, channel=channel, category=cat, description=text, priority=prio, status=status,
        status_note=(str(sr.get("status_notes"))[:500] if sr.get("status_notes") else None),
        lon=lon, lat=lat, address=(str(addr)[:300] if addr else None), neighborhood=(str(nb)[:80] if nb else None),
        citizen_ref=(str(ref)[:80] if ref else None),
        created_at=parse_ts(sr.get("requested_datetime")), updated_at=parse_ts(sr.get("updated_datetime")),
    )


def services() -> list[dict]:
    """Open311 GET /services karşılığı: çağrı merkezi yazılımı kategori listesini buradan alabilir."""
    return [{"service_code": k, "service_name": v[0], "group": v[1], "type": "realtime", "metadata": False,
             "keywords": ", ".join(dict(KEYWORDS).get(k, []))} for k, v in CATEGORIES.items()]
