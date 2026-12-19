"""Değiştirilemez denetim zinciri: her kayıt bir öncekinin hash'ini içerir."""
import hashlib
import json
from datetime import datetime, timezone

from psycopg import Connection

GENESIS = "0" * 64


def canonical(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def compute_hash(prev_hash: str, seq: int, ts: datetime, actor: str, tenant: str, action: str, payload) -> str:
    body = "|".join([prev_hash, str(seq), ts.astimezone(timezone.utc).isoformat(), actor, tenant, action, canonical(payload)])
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def append(conn: Connection, actor: str, tenant: str, action: str, payload: dict) -> dict:
    # Aynı anda iki kayıt aynı zincir başını kullanmasın
    conn.execute("SELECT pg_advisory_xact_lock(3170001)")
    prev = conn.execute("SELECT audit_last_hash() AS h").fetchone()["h"]
    row = conn.execute(
        "SELECT nextval(pg_get_serial_sequence('audit_log','seq')) AS seq, now() AS ts"
    ).fetchone()
    h = compute_hash(prev, row["seq"], row["ts"], actor, tenant, action, payload)
    conn.execute(
        "INSERT INTO audit_log (seq, ts, actor, tenant_id, action, payload, prev_hash, hash) "
        "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s)",
        (row["seq"], row["ts"], actor, tenant, action, canonical(payload), prev, h),
    )
    return {"seq": row["seq"], "hash": h}


def verify(rows) -> dict:
    """Zinciri baştan sona doğrular. rows: seq sırasına göre tüm kayıtlar."""
    prev = GENESIS
    n = 0
    for r in rows:
        expected = compute_hash(prev, r["seq"], r["ts"], r["actor"], r["tenant_id"], r["action"], r["payload"])
        if r["prev_hash"] != prev or r["hash"] != expected:
            return {"ok": False, "checked": n, "broken_at": r["seq"]}
        prev = r["hash"]
        n += 1
    return {"ok": True, "checked": n, "head": prev}
