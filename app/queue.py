import redis
from rq import Queue

from app.config import get_settings

settings = get_settings()

redis_conn = redis.from_url(settings.redis_url)
review_queue = Queue("reviews", connection=redis_conn)


def check_redis() -> bool:
    try:
        return bool(redis_conn.ping())
    except Exception:
        return False
