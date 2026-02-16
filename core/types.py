from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


QualityPreset = Literal["fast", "balanced", "accurate"]


@dataclass(slots=True)
class Segment:
    index: int
    start: float
    end: float
    text: str


@dataclass(slots=True)
class PipelineResult:
    source: str
    language: str | None
    artifacts: dict[str, str]
    metadata: dict
    transcriber_model: str | None = None
    transcriber_device: str | None = None


@dataclass(slots=True)
class TranscriptionResult:
    segments: list[Segment]
    language: str | None
    model_name: str
    device: str
