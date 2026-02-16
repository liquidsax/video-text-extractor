from __future__ import annotations

import logging

from rq import get_current_job

from core.errors import PipelineError
from core.pipeline import run_pipeline
from core.store import JobStore

logger = logging.getLogger(__name__)
store = JobStore()


def process_job_task(job_id: str) -> dict:
    logger.info("job started", extra={"job_id": job_id})

    payload = store.get_payload(job_id)
    if not payload:
        store.update_job(
            job_id,
            status="failed",
            progress=0,
            message="Missing job payload",
            error_code="PAYLOAD_NOT_FOUND",
            error_message="Payload was not found in Redis",
        )
        raise ValueError(f"Job payload not found for {job_id}")

    store.update_job(job_id, status="running", progress=1, message="Started", queue_health="ok")

    def progress_callback(progress: float, message: str) -> None:
        store.update_job(job_id, status="running", progress=progress, message=message, queue_health="ok")

    try:
        result = run_pipeline(job_id, payload, progress_callback)
        store.update_job(
            job_id,
            status="succeeded",
            progress=100,
            message="Completed",
            source=result.source,
            language=result.language,
            transcriber_model=result.transcriber_model or "",
            transcriber_device=result.transcriber_device or "",
            queue_health="ok",
            artifacts=result.artifacts,
            error_code="",
            error_message="",
        )
        logger.info("job finished", extra={"job_id": job_id})
        return {
            "job_id": job_id,
            "source": result.source,
            "language": result.language,
            "artifacts": result.artifacts,
        }
    except Exception as exc:
        error_code = "INTERNAL_ERROR"
        if isinstance(exc, PipelineError):
            error_code = exc.code

        rq_job = get_current_job()
        retries_left = rq_job.retries_left if rq_job else 0

        if retries_left and retries_left > 0:
            store.update_job(
                job_id,
                status="queued",
                message=f"Retrying after failure ({retries_left} retries left)",
                queue_health="ok",
                error_code=error_code,
                error_message=str(exc),
            )
        else:
            store.update_job(
                job_id,
                status="failed",
                progress=100,
                message="Failed",
                queue_health="ok",
                error_code=error_code,
                error_message=str(exc),
            )

        logger.exception("job failed", extra={"job_id": job_id, "error_code": error_code})
        raise
