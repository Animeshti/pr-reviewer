import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import get_settings
from app.queue import check_redis
from app.webhooks import router as webhook_router 
from fastapi import FastAPI, HTTPException, Response
from app.db import check_db, init_db, stats

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("pr-reviewer")


class HealthCheckFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "/health" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(HealthCheckFilter())

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        await asyncio.to_thread(init_db)
    except Exception:
        logger.exception("init_db failed; starting without tables")
    yield


app = FastAPI(title="AI PR Reviewer", version="0.1.0", lifespan=lifespan)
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

@app.get("/stats")
async def review_stats() -> dict:
    """Aggregate review counts, tokens and latency (no repo names or PR details)."""
    try:
        return await asyncio.to_thread(stats)
    except Exception:
        logger.exception("stats query failed")
        raise HTTPException(status_code=503, detail="database unavailable")


@app.get("/metrics")
async def metrics() -> Response:
    """Prometheus text format."""
    s = await review_stats()
    started = s["total"] - s["completed"] - s["failed"]
    lines = [
        "# HELP pr_reviewer_reviews_total Reviews by status.",
        "# TYPE pr_reviewer_reviews_total counter",
        f'pr_reviewer_reviews_total{{status="completed"}} {s["completed"]}',
        f'pr_reviewer_reviews_total{{status="failed"}} {s["failed"]}',
        f'pr_reviewer_reviews_total{{status="started"}} {started}',
        "# HELP pr_reviewer_tokens_total LLM tokens used.",
        "# TYPE pr_reviewer_tokens_total counter",
        f'pr_reviewer_tokens_total{{kind="prompt"}} {s["prompt_tokens"]}',
        f'pr_reviewer_tokens_total{{kind="completion"}} {s["completion_tokens"]}',
        "# HELP pr_reviewer_review_latency_ms_avg Mean latency of completed reviews.",
        "# TYPE pr_reviewer_review_latency_ms_avg gauge",
        f'pr_reviewer_review_latency_ms_avg {s["avg_latency_ms"]:.0f}',
    ]
    return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
