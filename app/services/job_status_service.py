import json

from redis import Redis

from app.celery_app import REDIS_URL


redis = Redis.from_url(REDIS_URL, decode_responses=True, socket_timeout=5)


def read_status(job_id: int):
    data = redis.get(f"adaptivelearnai:job:{job_id}")
    return json.loads(data) if data else None


def write_status(
    job_id: int,
    status: str,
    stage: str,
    progress: int,
    *,
    only_if_missing: bool = False,
    **details,
):
    record = {
        "job_id": str(job_id),
        "status": status,
        "stage": stage,
        "progress_percentage": progress,
        **details,
    }
    redis.set(
        f"adaptivelearnai:job:{job_id}",
        json.dumps(record),
        nx=only_if_missing,
    )
