from __future__ import annotations

import importlib
import platform
from functools import lru_cache
from pathlib import Path
from typing import Any

from core.config import Settings
from core.errors import TranscriptionError
from core.types import Segment


def resolve_device(settings: Settings) -> str:
    if settings.whisper_device != "auto":
        return settings.whisper_device
    if platform.system().lower() == "darwin":
        return "cpu"
    return "cuda"


@lru_cache(maxsize=4)
def _get_whisper_model_class() -> Any:
    try:
        module = importlib.import_module("faster_whisper")
        return module.WhisperModel
    except ModuleNotFoundError as exc:
        raise TranscriptionError(
            "faster-whisper runtime dependency is missing. Ensure 'requests' is installed in the image.",
            code="TRANSCRIBER_IMPORT_FAILED",
        ) from exc


@lru_cache(maxsize=4)
def _get_model_cached(model_name: str, device: str, compute_type: str) -> Any:
    model_cls = _get_whisper_model_class()
    return model_cls(model_name, device=device, compute_type=compute_type)


def _load_model_with_fallback(settings: Settings) -> tuple[Any, str]:
    primary_device = resolve_device(settings)
    primary_compute = settings.whisper_gpu_compute_type if primary_device == "cuda" else settings.whisper_cpu_compute_type

    try:
        return _get_model_cached(settings.whisper_model, primary_device, primary_compute), primary_device
    except TranscriptionError:
        raise
    except Exception:
        if primary_device != "cuda":
            raise

    # Fallback to CPU if CUDA init fails.
    fallback_device = "cpu"
    fallback_compute = settings.whisper_cpu_compute_type
    try:
        return _get_model_cached(settings.whisper_model, fallback_device, fallback_compute), fallback_device
    except TranscriptionError:
        raise


def transcribe_audio(audio_path: Path, settings: Settings, language: str | None = None) -> tuple[list[Segment], str | None]:
    model, _ = _load_model_with_fallback(settings)

    segments_iter, info = model.transcribe(
        str(audio_path),
        language=language,
        vad_filter=True,
        beam_size=5,
    )

    segments: list[Segment] = []
    for item in segments_iter:
        text = item.text.strip()
        if not text:
            continue
        segments.append(
            Segment(
                index=len(segments) + 1,
                start=float(item.start),
                end=float(item.end),
                text=text,
            )
        )

    if not segments:
        raise TranscriptionError("Whisper returned no segments")

    detected_language = info.language if info and getattr(info, "language", None) else language
    return segments, detected_language
