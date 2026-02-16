from __future__ import annotations

from rq import Queue, Retry

from core.config import get_settings
from core.redis_client import get_redis


def _retry_intervals(max_retries: int, base_seconds: int) -> list[int]:
    intervals: list[int] = []
    current = base_seconds
    for _ in range(max_retries):
        intervals.append(current)
        current *= 5
    return intervals


def enqueue_job(job_id: str, priority: str) -> str:
    settings = get_settings()
    redis_conn = get_redis()

    queue_name = settings.queue_high if priority == "high" else settings.queue_default
    queue = Queue(queue_name, connection=redis_conn)

    retry = Retry(max=settings.max_retries, interval=_retry_intervals(settings.max_retries, settings.retry_base_seconds))

    rq_job = queue.enqueue(
        "worker.tasks.process_job_task",
        job_id,
        retry=retry,
        job_timeout=settings.job_timeout_seconds,
    )

    return rq_job.id
