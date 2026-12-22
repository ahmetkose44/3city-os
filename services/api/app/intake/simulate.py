"""TEMSİLİ ALO 153 benzetimi: imzalı Open311 kayıtlarını web kancasına yollar (demo ve çağrı merkezi firması için örnek).

  docker compose exec api python -m app.intake.simulate --count 5 --interval 8
"""
import argparse
import json
import os
import random
import time
from datetime import datetime, timezone

import httpx

from .security import secrets, sign

SAMPLES = [
    ("1201", "Su arızası", "Sokakta su borusu patladı, yol su altında", 3),
    ("1202", "Su kesintisi", "Sabahtan beri mahallede su yok", 2),
    ("", "", "Rögar kapağı kırık, çocuklar için tehlikeli", 3),
    ("1305", "Çöp", "Konteyner üç gündür boşaltılmadı", 2),
    ("", "", "Sokak lambası iki gündür yanmıyor", 1),
    ("1410", "Yol", "Asfaltta büyük çukur var, araçlar zarar görüyor", 2),
    ("", "", "Otobüs durakta durmadan geçti", 1),
    ("", "", "Kaldırım işgali var, yürünmüyor", 1),
]
MAHALLE = ["Hidayet", "Fırat", "Çilesiz", "Bostanbaşı", "Kernek", "Tecde", "Yakınca", "Saray"]


def build(i: int) -> dict:
    code, name, desc, prio = random.choice(SAMPLES)
    now = datetime.now(timezone.utc).isoformat()
    return {"service_request_id": f"ALO153-{int(time.time())}-{i}", "service_code": code, "service_name": name,
            "description": desc, "status": "open", "requested_datetime": now, "updated_datetime": now,
            "address": f"{random.choice(MAHALLE)} Mahallesi", "priority": prio, "channel": "alo153",
            "citizen_ref": f"CM-{random.randint(100000, 999999)}"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=os.environ.get("INTAKE_SIM_URL", "http://localhost:8000"))
    ap.add_argument("--source", default="alo153")
    ap.add_argument("--count", type=int, default=3)
    ap.add_argument("--interval", type=float, default=5)
    a = ap.parse_args()
    secret = secrets().get(a.source)
    if not secret:
        raise SystemExit(f"INTAKE_SECRETS içinde {a.source} anahtarı yok")
    with httpx.Client(timeout=10) as client:
        for i in range(a.count):
            body = json.dumps(build(i), ensure_ascii=False).encode()
            ts = str(int(time.time()))
            r = client.post(f"{a.url}/api/v1/intake/{a.source}/requests", content=body,
                            headers={"Content-Type": "application/json", "X-3City-Timestamp": ts,
                                     "X-3City-Signature": sign(secret, ts, body)})
            print(r.status_code, r.text, flush=True)
            if i < a.count - 1:
                time.sleep(a.interval)


if __name__ == "__main__":
    main()
