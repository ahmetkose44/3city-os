"""TomTom DATEX II (v1.0 ad alanı, TomTom sürüm 13 şeması) akış yayını ayrıştırıcı.

TomTom trafik akışını ElaboratedDataPublication içinde `basicDataValue xsi:type="TravelTimeValue"` olarak verir:
travelTime, freeFlowSpeed, freeFlowTravelTime, travelTimeValueExtension/{averageSpeed, relativeSpeed,
trafficCondition, roadClosure}; konum affectedLocation/locationExtension/openlr/binary (base64). Güven için
`supplierCalculatedDataQuality` (0-1) ya da `accuracy` (yüzde) kullanılır. `forecast=true` kayıtlar tahmindir.
Ad alanından bağımsız okunur (yerel adlar), böylece sürüm farkları sorun çıkarmaz.
"""
from __future__ import annotations

import base64
import gzip
import xml.etree.ElementTree as ET
from datetime import datetime

from .flowpb import SpeedRec

XSI_TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"


def _ln(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(el, *path):
    cur = el
    for name in path:
        cur = next((c for c in cur if _ln(c.tag) == name), None) if cur is not None else None
    return cur


def _num(el, *path) -> float | None:
    x = _find(el, *path)
    if x is None:
        return None
    txt = (x.text or "").strip() or next((c.text for c in x if c.text and c.text.strip()), None)  # <speed><value>..
    try:
        return float(txt) if txt else None
    except ValueError:
        return None


def _time(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


def parse(data: bytes) -> list[dict]:
    """→ [{"id", "openlr": [bytes], "speed": SpeedRec, "free_flow_kmh", "time"}]"""
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    root = ET.fromstring(data)
    out = []
    pub_time = None
    for el in root.iter():
        name = _ln(el.tag)
        if name in ("timeDefault", "publicationTime") and pub_time is None:
            pub_time = _time(el.text)
        if name != "elaboratedData":
            continue
        bdv = _find(el, "basicDataValue")
        if bdv is None or not (bdv.get(XSI_TYPE) or "").endswith("TravelTimeValue"):
            continue
        ext = _find(bdv, "travelTimeValueExtension")
        forecast = (_find(el, "forecast") is not None and (_find(el, "forecast").text or "").strip() == "true")
        t = _time((_find(bdv, "time").text if _find(bdv, "time") is not None else None)) or pub_time
        q = _num(bdv, "supplierCalculatedDataQuality")
        acc = _num(bdv, "accuracy")
        conf = q if q is not None and q <= 1 else (q / 100 if q is not None else (acc / 100 if acc is not None else None))
        tt, ff, fft = _num(bdv, "travelTime"), _num(bdv, "freeFlowSpeed"), _num(bdv, "freeFlowTravelTime")
        sp = _num(ext, "averageSpeed") if ext is not None else None
        rel = _num(ext, "relativeSpeed") if ext is not None else None
        if rel is None and sp and ff:
            rel = sp / ff
        if rel is None and tt and fft:
            rel = fft / tt
        closure = ext is not None and _find(ext, "roadClosure") is not None
        cond = (_find(ext, "trafficCondition").text or "").strip() if ext is not None and _find(ext, "trafficCondition") is not None else None
        lrs = []
        loc = _find(bdv, "affectedLocation")
        if loc is not None:
            for b in loc.iter():
                if _ln(b.tag) == "binary" and b.text:
                    lrs.append(base64.b64decode(b.text.strip()))
        minutes = 0
        if forecast and t and pub_time:
            minutes = max(0, round((t - pub_time).total_seconds() / 60))
        out.append({"id": el.get("id"), "openlr": lrs, "time": t, "free_flow_kmh": ff,
                    "speed": SpeedRec(minutes_ahead=minutes, speed_kmh=sp, travel_time_s=tt, confidence=conf,
                                      rel_speed=round(min(rel, 1.5), 3) if rel is not None else None,
                                      condition=cond, closure=closure)})
    return out
