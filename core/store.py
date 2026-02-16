from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from redis import Redis

from core.config import Settings, get_settings
from core.redis_client import get_redis


STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_SUCCEEDED = "succeeded"
STATUS_FAILED = "failed"


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class JobStore:
    def __init__(self, redis_client: Redis | None = None, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.redis = redis_client or get_redis()

    def _job_key(self, job_id: str) -> str:
        return f"vte:job:{job_id}"

    def _payload_key(self, job_id: str) -> str:
        return f"vte:job:{job_id}:payload"

    def job_dir(self, job_id: str) -> Path:
        return self.settings.data_root / job_id

    def create_job(self, job_id: str, payload: dict) -> None:
        now = utcnow_iso()
        job_payload = {
            "job_id": job_id,
            "status": STATUS_QUEUED,
            "progress": "0",
            "message": "Queued",
            "queue_health": "unknown",
            "rq_job_id": "",
            "queue_name": "",
            "source": "",
            "language": "",
            "transcriber_model": "",
            "transcriber_device": "",
            "error_code": "",
            "error_message": "",
            "created_at": now,
            "updated_at": now,
            "artifacts_json": "{}",
        }

        self.redis.hset(self._job_key(job_id), mapping=job_payload)
        self.redis.set(self._payload_key(job_id), json.dumps(payload, ensure_ascii=False))
        self.job_dir(job_id).mkdir(parents=True, exist_ok=True)

    def get_payload(self, job_id: str) -> dict | None:
        value = self.redis.get(self._payload_key(job_id))
        if not value:
            return None
        return json.loads(value)

    def update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        progress: float | None = None,
        message: str | None = None,
        source: str | None = None,
        language: str | None = None,
        transcriber_model: str | None = None,
        transcriber_device: str | None = None,
        queue_health: str | None = None,
        rq_job_id: str | None = None,
        queue_name: str | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        artifacts: dict[str, str] | None = None,
    ) -> None:
        mapping: dict[str, str] = {"updated_at": utcnow_iso()}

        if status is not None:
            mapping["status"] = status
        if progress is not None:
            mapping["progress"] = f"{progress:.2f}"
        if message is not None:
            mapping["message"] = message
        if source is not None:
            mapping["source"] = source
        if language is not None:
            mapping["language"] = language
        if transcriber_model is not None:
            mapping["transcriber_model"] = transcriber_model
        if transcriber_device is not None:
            mapping["transcriber_device"] = transcriber_device
        if queue_health is not None:
            mapping["queue_health"] = queue_health
        if rq_job_id is not None:
            mapping["rq_job_id"] = rq_job_id
        if queue_name is not None:
            mapping["queue_name"] = queue_name
        if error_code is not None:
            mapping["error_code"] = error_code
        if error_message is not None:
            mapping["error_message"] = error_message
        if artifacts is not None:
            mapping["artifacts_json"] = json.dumps(artifacts, ensure_ascii=False)

        self.redis.hset(self._job_key(job_id), mapping=mapping)

    def get_job(self, job_id: str) -> dict | None:
        raw = self.redis.hgetall(self._job_key(job_id))
        if not raw:
            return None

        artifacts = json.loads(raw.get("artifacts_json") or "{}")
        return {
            "job_id": raw.get("job_id", job_id),
            "status": raw.get("status", STATUS_QUEUED),
            "progress": float(raw.get("progress", "0")),
            "message": raw.get("message") or None,
            "source": raw.get("source") or None,
            "language": raw.get("language") or None,
            "transcriber_model": raw.get("transcriber_model") or None,
            "transcriber_device": raw.get("transcriber_device") or None,
            "queue_health": raw.get("queue_health") or "unknown",
            "rq_job_id": raw.get("rq_job_id") or None,
            "queue_name": raw.get("queue_name") or None,
            "error_code": raw.get("error_code") or None,
            "error_message": raw.get("error_message") or None,
            "created_at": raw.get("created_at"),
            "updated_at": raw.get("updated_at"),
            "artifacts": artifacts,
        }

    def get_artifact_path(self, job_id: str, fmt: str) -> Path | None:
        job = self.get_job(job_id)
        if not job:
            return None

        artifacts = job.get("artifacts", {})
        path_value = artifacts.get(fmt)
        if not path_value:
            return None

        path = Path(path_value)
        if not path.exists():
            return None

        return path
