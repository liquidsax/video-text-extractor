from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from rq import Queue, Retry
from rq.exceptions import NoSuchJobError
from rq.job import Job
from rq.registry import DeferredJobRegistry, FailedJobRegistry, FinishedJobRegistry, ScheduledJobRegistry, StartedJobRegistry

from core.config import get_settings
from core.redis_client import get_rq_redis

QueueHealth = Literal["ok", "orphaned", "unknown"]


def _retry_intervals(max_retries: int, base_seconds: int) -> list[int]:
    intervals: list[int] = []
    current = base_seconds
    for _ in range(max_retries):
        intervals.append(current)
        current *= 5
    return intervals


@dataclass(slots=True)
class EnqueueResult:
    rq_job_id: str
    queue_name: str


def should_fail_orphaned_job(
    *,
    status: str,
    age_seconds: float | None,
    grace_seconds: int,
    queue_health: QueueHealth,
) -> bool:
    return status == "queued" and age_seconds is not None and age_seconds >= grace_seconds and queue_health == "orphaned"


def enqueue_job(job_id: str, priority: str) -> EnqueueResult:
    settings = get_settings()
    redis_conn = get_rq_redis()

    queue_name = settings.queue_high if priority == "high" else settings.queue_default
    queue = Queue(queue_name, connection=redis_conn)

    retry = Retry(max=settings.max_retries, interval=_retry_intervals(settings.max_retries, settings.retry_base_seconds))

    rq_job = queue.enqueue(
        "worker.tasks.process_job_task",
        job_id,
        retry=retry,
        job_timeout=settings.job_timeout_seconds,
    )

    return EnqueueResult(rq_job_id=rq_job.id, queue_name=queue_name)


def _is_job_in_any_registry(queue: Queue, rq_job_id: str) -> bool:
    registries = [
        StartedJobRegistry(queue=queue),
        DeferredJobRegistry(queue=queue),
        ScheduledJobRegistry(queue=queue),
        FinishedJobRegistry(queue=queue),
        FailedJobRegistry(queue=queue),
    ]
    return any(rq_job_id in registry.get_job_ids() for registry in registries)


def inspect_rq_job_health(rq_job_id: str | None, queue_names: list[str] | None = None) -> tuple[QueueHealth, str]:
    if not rq_job_id:
        return "unknown", "Missing rq_job_id"

    settings = get_settings()
    redis_conn = get_rq_redis()
    effective_queues = queue_names or [settings.queue_default, settings.queue_high]

    try:
        job = Job.fetch(rq_job_id, connection=redis_conn)
    except NoSuchJobError:
        return "orphaned", "Job hash missing in Redis"
    except Exception as exc:
        return "unknown", f"Unable to fetch RQ job: {exc}"

    try:
        raw_status = job.get_status(refresh=True)
        status = raw_status.value if hasattr(raw_status, "value") else str(raw_status)
    except Exception as exc:
        return "unknown", f"Unable to read RQ job status: {exc}"

    if status in {"started", "deferred", "scheduled", "finished", "failed", "stopped", "canceled"}:
        return "ok", f"RQ status: {status}"

    if status != "queued":
        return "unknown", f"Unexpected RQ status: {status}"

    for queue_name in effective_queues:
        try:
            queue = Queue(queue_name, connection=redis_conn)
            if rq_job_id in queue.get_job_ids():
                return "ok", f"Queued in {queue_name}"
            if _is_job_in_any_registry(queue, rq_job_id):
                return "ok", f"Tracked in {queue_name} registry"
        except Exception as exc:
            return "unknown", f"Unable to inspect queue '{queue_name}': {exc}"

    return "orphaned", "Queued status but missing in queue and registries"
