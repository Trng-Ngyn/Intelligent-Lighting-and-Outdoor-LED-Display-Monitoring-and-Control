import json
import os
from contextlib import contextmanager
from pathlib import Path

try:
    import psycopg
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
except ImportError:  # pragma: no cover - offline unit test environments without psycopg
    psycopg = None
    dict_row = None

    class Jsonb:  # type: ignore[no-redef]
        def __init__(self, obj):
            self.obj = obj

        def __repr__(self):
            return f"Jsonb({self.obj!r})"

        def to_json(self):
            return json.dumps(self.obj, default=str)


def secret(name, default=""):
    path = os.getenv(name + "_FILE")
    return Path(path).read_text().strip() if path else os.getenv(name, default)


@contextmanager
def connection(dicts=False):
    if psycopg is None:
        raise RuntimeError("psycopg is required for live PostgreSQL connections")
    row_factory = dict_row if dicts else None
    dsn = os.getenv("DATABASE_URL", "").strip()
    if dsn and not os.getenv("PGHOST"):
        pg_dsn = dsn.replace("postgresql+psycopg://", "postgresql://", 1)
        with psycopg.connect(
            pg_dsn, connect_timeout=5, autocommit=True, row_factory=row_factory,
        ) as conn:
            yield conn
        return
    with psycopg.connect(
        host=os.getenv("PGHOST", "timescaledb"), port=int(os.getenv("PGPORT", "5432")),
        dbname=os.getenv("PGDATABASE", "pccom_staging"), user=os.getenv("PGUSER", "postgres"),
        password=secret("PGPASSWORD"), connect_timeout=5,
        sslmode=os.getenv("PGSSLMODE", "prefer"), autocommit=True,
        row_factory=row_factory,
    ) as conn:
        yield conn


def scope_clause(alias="a"):
    return (
        "EXISTS (SELECT 1 FROM lighting.users_roles ur WHERE ur.user_id=%s "
        "AND ur.tenant_id=" + alias + ".tenant_id AND ur.site_id=" + alias + ".site_id)"
    )
