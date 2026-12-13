"""Web kancası imzası: HMAC-SHA256(gizli anahtar, "<zaman damgası>.<gövde>").

Çağrı merkezi her isteğe iki başlık ekler:
  X-3City-Timestamp: 1765600000            (Unix saniye)
  X-3City-Signature: sha256=<hex>
5 dakikadan eski istekler reddedilir (tekrar oynatma saldırısına karşı).
Anahtarlar INTAKE_SECRETS ile verilir: "alo153=uzun-rastgele-anahtar,beyaz_masa=..."
"""
import hashlib
import hmac
import os
import time

MAX_SKEW_S = 300


def secrets() -> dict[str, str]:
    out = {}
    for pair in os.environ.get("INTAKE_SECRETS", "").split(","):
        if "=" in pair:
            k, v = pair.split("=", 1)
            if k.strip() and v.strip():
                out[k.strip()] = v.strip()
    return out


def sign(secret: str, ts: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), ts.encode() + b"." + body, hashlib.sha256).hexdigest()


def verify(source: str, ts: str | None, signature: str | None, body: bytes, now: float | None = None) -> str | None:
    """Sorun yoksa None, varsa Türkçe hata metni döner."""
    secret = secrets().get(source)
    if not secret:
        return f"'{source}' kaynağı için anahtar tanımlı değil (INTAKE_SECRETS)"
    if not ts or not signature:
        return "İmza başlıkları eksik"
    try:
        skew = abs((now or time.time()) - int(ts))
    except ValueError:
        return "Geçersiz zaman damgası"
    if skew > MAX_SKEW_S:
        return "İstek çok eski veya saat farkı fazla"
    if not hmac.compare_digest(sign(secret, ts, body), signature):
        return "İmza doğrulanamadı"
    return None
