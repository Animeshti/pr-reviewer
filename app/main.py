import logging

from fastapi import FastAPI

from app.config import get_settings
from app.db import check_db
from app.queue import check_redis
from app.webhooks import router as webhook_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("pr-reviewer")

settings = get_settings()
app = FastAPI(title="AI PR Reviewer", version="0.1.0")
app.include_router(webhook_router)


@app.get("/health")
def health() -> dict:
    """Liveness: the process is up. No dependencies checked."""
    return {"status": "ok", "env": settings.app_env}


@app.get("/ready")
def ready() -> dict:
    """Readiness: Postgres and Redis are reachable."""
    db_ok, redis_ok = check_db(), check_redis()
    return {
        "status": "ok" if (db_ok and redis_ok) else "degraded",
        "postgres": db_ok,
        "redis": redis_ok,
    }
