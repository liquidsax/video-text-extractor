from __future__ import annotations

import logging
from datetime import datetime
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse

from core.config import get_settings
from core.logging_utils import configure_logging
from core.queueing import enqueue_job
from core.schemas import ArtifactsResponse, CreateJobRequest, CreateJobResponse, JobStatusResponse
from core.store import JobStore

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)

app = FastAPI(title=settings.app_name, version="0.1.0")
store = JobStore()


def _parse_datetime(raw: str | None) -> datetime:
    if not raw:
        return datetime.utcnow()
    return datetime.fromisoformat(raw)


@app.middleware("http")
async def api_key_middleware(request: Request, call_next):
    open_paths = {"/healthz", "/readyz", "/docs", "/openapi.json", "/docs/oauth2-redirect"}

    if request.url.path in open_paths or request.url.path.startswith("/redoc"):
        return await call_next(request)

    provided_key = request.headers.get("X-API-Key")
    if not provided_key:
        return JSONResponse(status_code=401, content={"detail": "Missing X-API-Key header"})

    if provided_key != settings.api_key:
        return JSONResponse(status_code=403, content={"detail": "Invalid API key"})

    return await call_next(request)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readyz")
def readyz() -> dict[str, str]:
    try:
        store.redis.ping()
        return {"status": "ready"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Redis unavailable: {exc}") from exc


@app.post("/v1/jobs", response_model=CreateJobResponse)
def create_job(payload: CreateJobRequest, x_api_key: str | None = Header(default=None)) -> CreateJobResponse:
    job_id = str(uuid4())
    payload_dict = payload.model_dump()

    store.create_job(job_id, payload_dict)

    try:
        enqueue_job(job_id, payload.priority)
    except Exception as exc:
        store.update_job(
            job_id,
            status="failed",
            progress=0,
            message="Failed to enqueue job",
            error_code="ENQUEUE_FAILED",
            error_message=str(exc),
        )
        raise HTTPException(status_code=500, detail=f"Failed to enqueue job: {exc}") from exc

    record = store.get_job(job_id)
    if not record:
        raise HTTPException(status_code=500, detail="Job was created but status record is missing")

    return CreateJobResponse(
        job_id=job_id,
        status=record["status"],
        created_at=_parse_datetime(record["created_at"]),
    )


@app.get("/v1/jobs/{job_id}", response_model=JobStatusResponse)
def get_job_status(job_id: str, x_api_key: str | None = Header(default=None)) -> JobStatusResponse:
    record = store.get_job(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")

    return JobStatusResponse(
        job_id=record["job_id"],
        status=record["status"],
        progress=record["progress"],
        message=record["message"],
        source=record["source"],
        language=record["language"],
        error_code=record["error_code"],
        error_message=record["error_message"],
        created_at=_parse_datetime(record["created_at"]),
        updated_at=_parse_datetime(record["updated_at"]),
        artifacts=record["artifacts"],
    )


@app.get("/v1/jobs/{job_id}/artifacts", response_model=ArtifactsResponse)
def get_job_artifacts(job_id: str, x_api_key: str | None = Header(default=None)) -> ArtifactsResponse:
    record = store.get_job(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")

    return ArtifactsResponse(job_id=job_id, status=record["status"], artifacts=record["artifacts"])


@app.get("/v1/jobs/{job_id}/result")
def download_result(
    job_id: str,
    format: str = Query(alias="format", pattern="^(txt|srt|json)$"),
    x_api_key: str | None = Header(default=None),
):
    record = store.get_job(job_id)
    if not record:
        raise HTTPException(status_code=404, detail="Job not found")

    if record["status"] != "succeeded":
        raise HTTPException(status_code=409, detail=f"Job status is {record['status']}, result unavailable")

    file_path = store.get_artifact_path(job_id, format)
    if not file_path:
        raise HTTPException(status_code=404, detail=f"Result format '{format}' not found")

    media_types = {"txt": "text/plain", "srt": "application/x-subrip", "json": "application/json"}
    filename = f"{job_id}.{format}"
    return FileResponse(path=file_path, media_type=media_types[format], filename=filename)
