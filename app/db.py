"""Postgres access: SQLAlchemy engine on pg8000 (pure Python).

Functions are blocking. From async code call them with
`await asyncio.to_thread(fn, ...)`; plain `def` background tasks can call directly.
"""
import ssl

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.config import get_settings

settings = get_settings()

_url = make_url(settings.database_url)
_local_hosts = {"localhost", "127.0.0.1", "db", None}

# Cloud Postgres (Neon, etc.) requires SSL; local/docker Postgres doesn't.
_connect_args = {"timeout": 15}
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


# --- schema ---------------------------------------------------------------

_SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS webhook_deliveries (
        delivery_id  TEXT PRIMARY KEY,
        event        TEXT NOT NULL,
        received_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reviews (
        id                BIGSERIAL PRIMARY KEY,
        delivery_id       TEXT,
        repo              TEXT NOT NULL,
        pr_number         INTEGER NOT NULL,
        head_sha          TEXT,
        status            TEXT NOT NULL DEFAULT 'started',
        prompt_version    TEXT,
        model             TEXT,
        findings_count    INTEGER,
        posted_count      INTEGER,
        prompt_tokens     INTEGER,
        completion_tokens INTEGER,
        latency_ms        INTEGER,
        error             TEXT,
        created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
        finished_at       TIMESTAMPTZ
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_reviews_repo_pr ON reviews (repo, pr_number)",
    "CREATE INDEX IF NOT EXISTS idx_reviews_created ON reviews (created_at DESC)",
]


def init_db() -> None:
    """Create tables if missing. Safe to call on every startup."""
    with engine.begin() as conn:
        for stmt in _SCHEMA:
            conn.execute(text(stmt))


# --- webhook dedupe -------------------------------------------------------

def claim_delivery(delivery_id: str, event: str) -> bool:
    """True if this X-GitHub-Delivery id is new (process it); False if seen."""
    with engine.begin() as conn:
        row = conn.execute(
            text(
                "INSERT INTO webhook_deliveries (delivery_id, event) "
                "VALUES (:d, :e) ON CONFLICT (delivery_id) DO NOTHING "
                "RETURNING delivery_id"
            ),
            {"d": delivery_id, "e": event},
        ).first()
        return row is not None


def release_delivery(delivery_id: str) -> None:
    """Un-claim a delivery so a GitHub redelivery gets processed."""
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM webhook_deliveries WHERE delivery_id = :d"),
            {"d": delivery_id},
        )


# --- review history -------------------------------------------------------

def start_review(delivery_id, repo, pr_number, head_sha, prompt_version, model) -> int:
    with engine.begin() as conn:
        return conn.execute(
            text(
                "INSERT INTO reviews "
                "(delivery_id, repo, pr_number, head_sha, prompt_version, model) "
                "VALUES (:d, :r, :n, :s, :p, :m) RETURNING id"
            ),
            {"d": delivery_id, "r": repo, "n": pr_number, "s": head_sha,
             "p": prompt_version, "m": model},
        ).scalar_one()


def finish_review(review_id, *, findings_count, posted_count,
                  prompt_tokens, completion_tokens, latency_ms) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE reviews SET status = 'completed', findings_count = :f, "
                "posted_count = :pc, prompt_tokens = :pt, completion_tokens = :ct, "
                "latency_ms = :l, finished_at = now() WHERE id = :id"
            ),
            {"f": findings_count, "pc": posted_count, "pt": prompt_tokens,
             "ct": completion_tokens, "l": latency_ms, "id": review_id},
        )


def fail_review(review_id, error: str, latency_ms: int | None = None) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE reviews SET status = 'failed', error = :e, latency_ms = :l, "
                "finished_at = now() WHERE id = :id"
            ),
            {"e": error[:2000], "l": latency_ms, "id": review_id},
        )


def recent_reviews(limit: int = 20) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT id, repo, pr_number, head_sha, status, findings_count, "
                "posted_count, prompt_tokens, completion_tokens, latency_ms, created_at "
                "FROM reviews ORDER BY created_at DESC LIMIT :n"
            ),
            {"n": limit},
        ).mappings()
        return [dict(r) for r in rows]


def stats() -> dict:
    """Aggregates for the /metrics endpoint (Dec 15)."""
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT count(*) AS total, "
                "count(*) FILTER (WHERE status = 'completed') AS completed, "
                "count(*) FILTER (WHERE status = 'failed') AS failed, "
                "COALESCE(sum(prompt_tokens), 0) AS prompt_tokens, "
                "COALESCE(sum(completion_tokens), 0) AS completion_tokens, "
                "COALESCE(avg(latency_ms) FILTER (WHERE status = 'completed'), 0) "
                "AS avg_latency_ms FROM reviews"
            )
        ).mappings().one()
        out = dict(row)
        out["avg_latency_ms"] = float(out["avg_latency_ms"])
        out["prompt_tokens"] = int(out["prompt_tokens"])
        out["completion_tokens"] = int(out["completion_tokens"])
        return out