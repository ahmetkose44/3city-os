"""Yedek yol: çağrı merkezi web kancası gönderemiyorsa, onun API'si her INTAKE_POLL_INTERVAL_S (30) sn'de sorgulanır.

INTAKE_POLL="alo153=https://cagri.example/api/open311/requests.json"
INTAKE_POLL_TOKEN_ALO153=...   (varsa Authorization: Bearer)
İstek: GET <url>?updated_after=<son imleç>  Yanıt: ServiceRequest dizisi ya da {"requests": [...]}
"""
import os
import time

import httpx

from ..db import tenant_tx
from .open311 import parse_ts
from .service import ingest
from .. import config

INTERVAL = int(os.environ.get("INTAKE_POLL_INTERVAL_S", "30"))


def sources() -> dict[str, str]:
    return {k.strip(): v.strip() for k, v in (p.split("=", 1) for p in os.environ.get("INTAKE_POLL", "").split(",") if "=" in p)}


def poll_once(client: httpx.Client, source: str, url: str) -> int:
    with tenant_tx(config.METRO) as c:
        row = c.execute("SELECT cursor FROM intake_cursor WHERE source_system=%s", (source,)).fetchone()
    cursor = row["cursor"] if row else None
    headers = {}
    token = os.environ.get(f"INTAKE_POLL_TOKEN_{source.upper()}")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = client.get(url, params={"updated_after": cursor} if cursor else {}, headers=headers)
    r.raise_for_status()
    data = r.json()
    items = data.get("requests", []) if isinstance(data, dict) else data
    newest = parse_ts(cursor)
    n = 0
    with tenant_tx(config.METRO) as c:
        for sr in items:
            if not isinstance(sr, dict):
                continue
            with c.transaction():
                if ingest(c, source, "poll", sr)["outcome"] == "created":
                    n += 1
            t = parse_ts(sr.get("updated_datetime")) or parse_ts(sr.get("requested_datetime"))
            if t and (newest is None or t > newest):
                newest = t
        if newest:
            c.execute("""INSERT INTO intake_cursor (source_system, cursor) VALUES (%s,%s)
                         ON CONFLICT (source_system) DO UPDATE SET cursor=excluded.cursor, updated_at=now()""",
                      (source, newest.isoformat()))
    return n


def main():
    srcs = sources()
    if not srcs:
        print("INTAKE_POLL tanımlı değil; çekme işçisi beklemede (web kancası kullanılıyor).", flush=True)
        while True:
            time.sleep(3600)
    with httpx.Client(timeout=20) as client:
        while True:
            for source, url in srcs.items():
                try:
                    n = poll_once(client, source, url)
                    if n:
                        print(f"{source}: {n} yeni kayıt", flush=True)
                except Exception as e:
                    print(f"{source} çekme hatası: {e}", flush=True)
            time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
