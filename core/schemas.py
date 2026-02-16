from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from core.types import QualityPreset

AllowedFormat = Literal["txt", "srt", "json"]
Priority = Literal["normal", "high"]
QueueHealth = Literal["ok", "orphaned", "unknown"]


class CreateJobRequest(BaseModel):
    url: str = Field(min_length=1)
    preferred_langs: list[str] = Field(default_factory=lambda: ["zh-Hans", "zh", "en"])
    force_whisper: bool = False
    output_formats: list[AllowedFormat] = Field(default_factory=lambda: ["txt", "srt", "json"])
    whisper_language: str | None = None
    quality_preset: QualityPreset = "balanced"
    vocab_hints: list[str] = Field(default_factory=list)
    priority: Priority = "normal"

    @field_validator("output_formats")
    @classmethod
    def validate_output_formats(cls, value: list[AllowedFormat]) -> list[AllowedFormat]:
        dedup = list(dict.fromkeys(value))
        if not dedup:
            raise ValueError("output_formats cannot be empty")
        return dedup

    @field_validator("vocab_hints")
    @classmethod
    def validate_vocab_hints(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if item and item.strip()]
        return list(dict.fromkeys(cleaned))


class CreateJobResponse(BaseModel):
    job_id: str
    status: str
    created_at: datetime


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    progress: float
    message: str | None = None
    source: str | None = None
    language: str | None = None
    transcriber_model: str | None = None
    transcriber_device: str | None = None
    queue_health: QueueHealth = "unknown"
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    artifacts: dict[str, str] = Field(default_factory=dict)


class ArtifactsResponse(BaseModel):
    job_id: str
    status: str
    artifacts: dict[str, str]


class PreviewSegment(BaseModel):
    index: int
    start: float
    end: float
    text: str


class JobPreviewResponse(BaseModel):
    job_id: str
    source: str | None = None
    language: str | None = None
    video_url: str | None = None
    plain_text: str
    segments: list[PreviewSegment] = Field(default_factory=list)
