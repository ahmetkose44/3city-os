"""Copernicus Data Space Ecosystem (CDSE) Sentinel Hub Statistical API.

Ücretsiz hesap: dataspace.copernicus.eu üzerinde kayıt, sonra "Sentinel Hub > OAuth clients" ile istemci kimliği
ve gizli anahtar (CDSE_CLIENT_ID / CDSE_CLIENT_SECRET, yalnız .env). Aylık 10.000 istek ve 10.000 işlem birimi;
bütçe api_quota tablosunda tutulur (provider 'cdse').
"""
from __future__ import annotations

import logging
import time
from datetime import date

import httpx

from .. import config
from ..redact import redact

_tok: dict = {"v": None, "exp": 0.0}


log = logging.getLogger("env")


class QuotaExceeded(RuntimeError):
    """Aylık istek ya da işlem birimi (PU) kotası bitti: bu ay başka istek atılmaz."""


class RateLimited(RuntimeError):
    """Dakikalık sınır: birkaç denemeden sonra da geçmediyse tur bırakılır, sonraki turda kalınan yerden devam edilir."""


# Son 60 saniyede harcanan PU ve istek: dakika sınırının (300 PU, 300 istek) altında kalmak için hız ayarı
_window: list[tuple[float, float]] = []
PU_LAST = {"spent": 0.0}


def enabled() -> bool:
    return bool(config.CDSE_CLIENT_ID and config.CDSE_CLIENT_SECRET)


def token() -> str:
    if _tok["v"] and time.time() < _tok["exp"] - 60:
        return _tok["v"]
    with httpx.Client(timeout=30) as c:
        r = c.post(config.CDSE_TOKEN_URL, data={"grant_type": "client_credentials", "client_id": config.CDSE_CLIENT_ID,
                                                "client_secret": config.CDSE_CLIENT_SECRET})
        if r.status_code in (400, 401):
            raise RuntimeError("CDSE oturumu açılamadı: istemci kimliği ya da gizli anahtar hatalı")
        r.raise_for_status()
        j = r.json()
    _tok.update(v=j["access_token"], exp=time.time() + float(j.get("expires_in", 600)))
    return _tok["v"]


def take(conn, product: str, n: int = 1) -> bool:
    month = date.today().replace(day=1)
    conn.execute("INSERT INTO api_quota (provider, product, month, used, budget) VALUES ('cdse', %s, %s, 0, %s) "
                 "ON CONFLICT (provider, product, month) DO UPDATE SET budget = EXCLUDED.budget",
                 (product, month, config.CDSE_BUDGET))
    # tüm CDSE ürünleri tek hesabın kotasını paylaşır: toplam kullanım da bütçeyi aşmasın
    total = conn.execute("SELECT coalesce(sum(used), 0) AS u FROM api_quota WHERE provider='cdse' AND month=%s",
                         (month,)).fetchone()
    used = total["u"] if isinstance(total, dict) else total[0]
    if used + n > config.CDSE_BUDGET or pu_used(conn) >= config.CDSE_PU_BUDGET:
        return False
    conn.execute("UPDATE api_quota SET used = used + %s, last_at = now() WHERE provider='cdse' AND product=%s AND month=%s",
                 (n, product, month))
    return True


def add_pu(conn, product: str, pu: float):
    if pu:
        conn.execute("UPDATE api_quota SET pu = pu + %s WHERE provider='cdse' AND product=%s AND month=date_trunc('month', now())::date",
                     (pu, product))


def pu_used(conn) -> float:
    r = conn.execute("SELECT coalesce(sum(pu), 0) AS p FROM api_quota WHERE provider='cdse' AND month=date_trunc('month', now())::date").fetchone()
    return float(r["p"] if isinstance(r, dict) else r[0])


def note(conn, product: str, error: str | None):
    if error:
        conn.execute("UPDATE api_quota SET last_error=%s, last_error_at=now() WHERE provider='cdse' AND product=%s "
                     "AND month=date_trunc('month', now())::date", (redact(error)[:300], product))
    else:
        conn.execute("UPDATE api_quota SET last_error=NULL, last_error_at=NULL WHERE provider='cdse' AND product=%s", (product,))


def body(geometry: dict, data: dict, evalscript: str, start: str, end: str, interval: str, res_deg: float) -> dict:
    return {
        "input": {"bounds": {"geometry": geometry, "properties": {"crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84"}},
                  "data": [data]},
        "aggregation": {"timeRange": {"from": start, "to": end}, "aggregationInterval": {"of": interval},
                        "evalscript": evalscript, "resx": res_deg, "resy": res_deg},
        "calculations": {"default": {}},
    }


def _pace():
    now = time.time()
    while _window and now - _window[0][0] > 60:
        _window.pop(0)
    pu = sum(p for _, p in _window)
    if len(_window) >= config.CDSE_REQ_PER_MIN or pu >= config.CDSE_PU_PER_MIN:
        wait = 60 - (now - _window[0][0]) + 0.5
        time.sleep(max(0.5, wait))
        return _pace()
    if _window:                                  # istekleri aralıklı gönder (ani yığılma 429 doğurur)
        gap = 60 / config.CDSE_REQ_PER_MIN - (now - _window[-1][0])
        if gap > 0:
            time.sleep(gap)


def _retry_after(r: httpx.Response, attempt: int) -> float:
    v = r.headers.get("retry-after")
    try:
        sec = float(v)
        return sec / 1000 if sec > 300 else sec      # Sentinel Hub bazen milisaniye döndürür
    except (TypeError, ValueError):
        return min(60, 5 * 2 ** attempt)


def statistics(req: dict) -> list[dict]:
    """Dönen: [{from, to, mean, max, samples, nodata}] (ilk çıktının ilk bandı). Harcanan PU: PU_LAST['spent']."""
    for attempt in range(5):
        _pace()
        with httpx.Client(timeout=90) as c:
            r = c.post(config.CDSE_STATS_URL, json=req, headers={"Authorization": "Bearer " + token()})
        pu = float(r.headers.get("x-processingunits-spent") or 0)
        _window.append((time.time(), pu))
        PU_LAST["spent"] = pu
        text = r.text[:300] if r.status_code >= 400 else ""
        if r.status_code == 403 and "INSUFFICIENT" in text.upper():
            raise QuotaExceeded("Copernicus aylık kotası bitti (istek ya da işlem birimi)")
        if r.status_code == 429:
            if "month" in text.lower() or "insufficient" in text.lower():
                raise QuotaExceeded("Copernicus aylık kotası bitti")
            wait = _retry_after(r, attempt)
            log.warning("Copernicus 429 (dakika sınırı), %s. deneme, %.1f sn bekleniyor", attempt + 1, wait)
            time.sleep(wait)
            continue
        if r.status_code >= 500 and attempt < 4:
            time.sleep(min(60, 5 * 2 ** attempt))
            continue
        r.raise_for_status()
        return parse(r.json())
    raise RateLimited("Copernicus dakika sınırı: 5 denemede geçmedi")


def parse(j: dict) -> list[dict]:
    out = []
    for d in j.get("data") or []:
        if d.get("error"):
            continue
        outputs = d.get("outputs") or {}
        o = outputs.get("default") or next(iter(outputs.values()), {})
        bands = o.get("bands") or {}
        st = (next(iter(bands.values()), {}) or {}).get("stats") or {}
        samples = int(st.get("sampleCount") or 0)
        nodata = int(st.get("noDataCount") or 0)
        mean = st.get("mean")
        if isinstance(mean, str) or samples <= nodata:      # "NaN" ya da tümü maskeli
            mean = None
        mx = st.get("max")
        out.append({"from": d["interval"]["from"][:10], "to": d["interval"]["to"][:10], "mean": mean,
                    "max": None if isinstance(mx, str) or mean is None else mx, "samples": samples, "nodata": nodata})
    return out
