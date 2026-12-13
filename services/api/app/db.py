"""Veritabanı bağlantısı. Her istek kendi kiracısıyla (app.tenant) bir işlem içinde çalışır."""
from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from . import config

_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(config.DATABASE_URL, min_size=1, max_size=10, open=True,
                               kwargs={"row_factory": dict_row})
    return _pool


@contextmanager
def tenant_tx(tenant: str):
    """Kiracıya bağlı işlem: satır düzeyi güvenlik bu ayarı kullanır."""
    with pool().connection() as conn:
        with conn.transaction():
            conn.execute("SELECT set_config('app.tenant', %s, true)", (tenant,))
            yield conn
