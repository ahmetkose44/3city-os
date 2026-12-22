"""Mevcut veritabanına yeni şema göçlerini uygular.

docker-entrypoint-initdb.d göçleri yalnız boş birimde çalıştırır. 014 ve öncesi her kurulumda initdb ile gelmiştir;
015 ve sonrası burada (seed her açılışta) uygulanır ve kaydedilir. Bu dosyalar tekrar çalıştırılabilir yazılmalıdır.
"""
import glob
import os

BASELINE = "014"   # bu numaraya kadar olanlar initdb ile gelmiş sayılır


def migrations_dir() -> str:
    for p in (os.environ.get("MIGRATIONS_DIR", ""), "/data/sql-migrations",
              os.path.join(os.path.dirname(__file__), "..", "..", "..", "data", "sql-migrations")):
        if p and os.path.isdir(p):
            return p
    return ""


def pending(applied: set[str], files: list[str]) -> list[str]:
    out = []
    for f in sorted(files):
        name = os.path.basename(f)
        if name[:3] <= BASELINE or name in applied:
            continue
        out.append(f)
    return out


def run(cur) -> list[str]:
    d = migrations_dir()
    if not d:
        print("Göç klasörü bulunamadı, atlanıyor.")
        return []
    cur.execute("CREATE TABLE IF NOT EXISTS schema_migration (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
    cur.execute("SELECT name FROM schema_migration")
    applied = {r[0] if not isinstance(r, dict) else r["name"] for r in cur.fetchall()}
    done = []
    for f in pending(applied, glob.glob(os.path.join(d, "*.sql"))):
        with open(f, encoding="utf-8") as fh:
            cur.execute(fh.read())
        cur.execute("INSERT INTO schema_migration (name) VALUES (%s) ON CONFLICT DO NOTHING", (os.path.basename(f),))
        done.append(os.path.basename(f))
        print(f"Göç uygulandı: {os.path.basename(f)}")
    return done
