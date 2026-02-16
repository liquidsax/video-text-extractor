from __future__ import annotations

from dataclasses import dataclass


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
