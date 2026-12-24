"""Gizli bilgileri metinden ayıklama: hata kayıtları, günlükler ve API yanıtları anahtar sızdırmasın.

TomTom'un eski uçları ve NASA FIRMS anahtarı adreste taşır; httpx hataları ve INFO günlükleri tam adresi yazar.
"""
from __future__ import annotations

import logging
import os
import re

_QUERY = re.compile(r"(?i)([?&;](?:key|api_key|apikey|api-key|token|access_token|secret|client_secret|password|sig|signature)=)[^&\s\"'<>]+")
_HEADER = re.compile(r"(?i)((?:authorization|tomtom-api-key|x-api-key|api-key)[\"']?\s*[:=]\s*[\"']?)(?:bearer\s+|basic\s+)?[^\s\"',}]+")
_SECRET_ENVS = ("TOMTOM_API_KEY", "FIRMS_API_KEY", "OPENSKY_CLIENT_SECRET", "ANTHROPIC_API_KEY", "BLUESKY_APP_PASSWORD",
                "SMS_PASSWORD", "FCM_ACCESS_TOKEN", "CITIZEN_PEPPER", "EARTHDATA_TOKEN", "NY511_PASSWORD", "GOOGLE_MAPS_API_KEY",
                "CDSE_CLIENT_SECRET", "OPENMETEO_API_KEY")


def _literals() -> list[str]:
    vals = [os.environ.get(k, "") for k in _SECRET_ENVS]
    for pair in (os.environ.get("INTAKE_SECRETS") or "").split(","):
        if "=" in pair:
            vals.append(pair.split("=", 1)[1])
    return sorted((v for v in vals if len(v) >= 6), key=len, reverse=True)


def redact(text) -> str:
    if text is None:
        return text
    s = str(text)
    for v in _literals():               # adres yolunda taşınan anahtarlar (FIRMS) için de
        s = s.replace(v, "***")
    s = _QUERY.sub(r"\1***", s)
    return _HEADER.sub(r"\1***", s)


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001
            return True
        clean = redact(msg)
        if clean != msg:
            record.msg, record.args = clean, ()
        return True


def install_log_redaction():
    """httpx/httpcore her isteğin tam adresini INFO düzeyinde yazar: susturulur; kalan kayıtlar ayıklanır."""
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    f = RedactFilter()
    root = logging.getLogger()
    root.addFilter(f)
    for h in root.handlers:
        h.addFilter(f)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.addFilter(f)
        for h in lg.handlers:
            h.addFilter(f)
