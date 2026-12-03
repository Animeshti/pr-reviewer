import ssl

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.config import get_settings

settings = get_settings()

_url = make_url(settings.database_url)
_local_hosts = {"localhost", "127.0.0.1", "db", None}

# Cloud Postgres (Neon, etc.) requires SSL; local/docker Postgres doesn't.
_connect_args = {}
if _url.host not in _local_hosts:
    _connect_args["ssl_context"] = ssl.create_default_context()

engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    connect_args=_connect_args,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def check_db() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False