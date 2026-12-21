"""NASA Earthdata: CMR'de dosya arama ve LAADS / LANCE arşivinden indirme.

Jeton yalnız EARTHDATA_TOKEN ortam değişkeninden okunur, adreslere eklenmez, günlüğe yazılmaz (app/redact.py).
CMR araması jetonsuz da çalışır; indirme için Earthdata Login jetonu ve LAADS DAAC uygulama izni gerekir.
"""
from __future__ import annotations

import os
import tempfile
from datetime import date, timedelta
from urllib.parse import urlparse

import httpx

from .. import config

HDF5_MAGIC = b"\x89HDF\r\n\x1a\n"
TRUSTED = (".earthdata.nasa.gov", ".eosdis.nasa.gov")     # yönlendirmede jetonun gidebileceği alanlar
UA = "3city-os/0.1 (night-lights)"


class AuthError(RuntimeError):
    """Jeton geçersiz, süresi dolmuş ya da LAADS izni verilmemiş."""


def enabled() -> bool:
    return bool(config.EARTHDATA_TOKEN)


def search(product: str, bbox, start: date, end: date) -> list[dict]:
    """Ürünün tarih aralığındaki, bbox'a değen dosyaları döndürür: [{name, url, night}]."""
    from .blackmarble import night_of
    params = {"short_name": product, "bounding_box": ",".join(f"{x:.4f}" for x in bbox),
              "temporal": f"{start.isoformat()}T00:00:00Z,{(end + timedelta(days=1)).isoformat()}T00:00:00Z",
              "page_size": 200, "sort_key": "-start_date"}
    with httpx.Client(timeout=40, headers={"User-Agent": UA}) as c:
        r = c.get(config.NTL_CMR_URL.rstrip("/") + "/search/granules.json", params=params)
        r.raise_for_status()
        entries = (r.json().get("feed") or {}).get("entry") or []
    out, seen = [], set()
    for e in entries:
        url = next((lk["href"] for lk in e.get("links") or []
                    if lk.get("href", "").startswith("https://") and lk["href"].endswith(".h5")
                    and "data#" in lk.get("rel", "")), None)
        if not url:
            continue
        name = url.rsplit("/", 1)[-1]
        n = night_of(name)
        if n is None or name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "url": url, "night": n, "product": product})
    return out


def _trusted(url: str) -> bool:
    host = urlparse(url).hostname or ""
    return host.endswith(TRUSTED) or host in ("earthdata.nasa.gov",)


def download(url: str) -> str:
    """Dosyayı geçici bir yola indirir ve yolunu döndürür. Çağıran siler."""
    headers = {"User-Agent": UA}
    fd, path = tempfile.mkstemp(suffix=".h5", prefix="ntl-")
    os.close(fd)
    try:
        with httpx.Client(timeout=httpx.Timeout(60, read=300), follow_redirects=False) as c:
            for _ in range(6):
                h = dict(headers)
                if _trusted(url):
                    h["Authorization"] = "Bearer " + config.EARTHDATA_TOKEN
                with c.stream("GET", url, headers=h) as r:
                    if r.is_redirect:
                        loc = r.headers.get("location", "")
                        if "urs.earthdata.nasa.gov/oauth" in loc:
                            raise AuthError("Earthdata jetonu kabul edilmedi (giriş sayfasına yönlendirdi)")
                        url = str(r.url.join(loc))
                        continue
                    if r.status_code in (401, 403):
                        raise AuthError(f"NASA erişimi reddetti (HTTP {r.status_code}): jeton ya da LAADS izni")
                    r.raise_for_status()
                    with open(path, "wb") as f:
                        for chunk in r.iter_bytes(1 << 20):
                            f.write(chunk)
                break
            else:
                raise RuntimeError("çok fazla yönlendirme")
        with open(path, "rb") as f:
            head = f.read(8)
        if head != HDF5_MAGIC:
            raise AuthError("indirilen dosya HDF5 değil (büyük olasılıkla giriş sayfası): jeton ya da LAADS izni")
        return path
    except BaseException:
        os.unlink(path)
        raise
