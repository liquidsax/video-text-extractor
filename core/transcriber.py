from __future__ import annotations

import importlib
import platform
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from core.config import Settings
from core.errors import TranscriptionError
from core.types import QualityPreset, Segment, TranscriptionResult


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


def _resolve_model_name(settings: Settings, preset: QualityPreset, device: str) -> str:
    if preset == "fast":
        return "small"
    if preset == "accurate":
        return settings.whisper_accurate_model
    if device == "cuda":
        return settings.whisper_gpu_balanced_model
    return settings.whisper_cpu_balanced_model


def _resolve_beam_size(preset: QualityPreset) -> int:
    if preset == "fast":
        return 3
    if preset == "accurate":
        return 8
    return 5


def _looks_like_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text))


def _normalize_segment_text(text: str) -> str:
    normalized = text.strip()
    if not normalized:
        return ""

    normalized = re.sub(r"\s+", " ", normalized)
    normalized = re.sub(r"\s+([,.;:!?，。！？；：])", r"\1", normalized)

    if _looks_like_cjk(normalized):
        normalized = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", normalized)
        normalized = normalized.replace(",", "，").replace(";", "；").replace(":", "：")
        normalized = normalized.replace("!", "！").replace("?", "？")
        normalized = re.sub(r"([，。！？；：])\s+", r"\1", normalized)

    return normalized.strip()


def _postprocess_segments(segments: list[Segment]) -> list[Segment]:
    if not segments:
        return []

    merged: list[Segment] = []
    for segment in segments:
        text = _normalize_segment_text(segment.text)
        if not text:
            continue

        if not merged:
            merged.append(Segment(index=1, start=segment.start, end=segment.end, text=text))
            continue

        prev = merged[-1]
        gap = max(0.0, segment.start - prev.end)
        if prev.text == text and gap <= 0.2:
            prev.end = segment.end
            continue

        prev_terminal = prev.text.endswith(("。", "！", "？", ".", "!", "?"))
        should_merge = gap <= 0.28 and (len(prev.text) <= 8 or not prev_terminal)

        if should_merge:
            joiner = "" if (_looks_like_cjk(prev.text) or _looks_like_cjk(text)) else " "
            prev.text = f"{prev.text}{joiner}{text}".strip()
            prev.end = segment.end
            continue

        merged.append(Segment(index=0, start=segment.start, end=segment.end, text=text))

    for idx, segment in enumerate(merged, start=1):
        segment.index = idx

    return merged


def _build_initial_prompt(vocab_hints: list[str], language: str | None) -> str | None:
    hints = [item.strip() for item in vocab_hints if item and item.strip()]
    if not hints:
        return None
    if language and language.lower().startswith("zh"):
        return "请优先识别以下术语：" + "、".join(hints)
    return "Prioritize these terms during transcription: " + ", ".join(hints)


def _load_model_with_fallback(settings: Settings, model_name: str) -> tuple[Any, str]:
    primary_device = resolve_device(settings)
    attempts: list[tuple[str, str]] = []
    if primary_device == "cuda":
        attempts.append(("cuda", settings.whisper_gpu_compute_type))
        if settings.whisper_gpu_fallback_compute_type != settings.whisper_gpu_compute_type:
            attempts.append(("cuda", settings.whisper_gpu_fallback_compute_type))
        attempts.append(("cpu", settings.whisper_cpu_compute_type))
    else:
        attempts.append((primary_device, settings.whisper_cpu_compute_type))

    last_exception: Exception | None = None
    for device, compute in attempts:
        try:
            return _get_model_cached(model_name, device, compute), device
        except TranscriptionError:
            raise
        except Exception as exc:
            last_exception = exc

    detail = str(last_exception) if last_exception else "unknown model init error"
    raise TranscriptionError(
        f"Unable to initialize Whisper model '{model_name}' on available devices: {detail}",
        code="TRANSCRIBER_INIT_FAILED",
    )


def transcribe_audio(
    audio_path: Path,
    settings: Settings,
    language: str | None = None,
    quality_preset: QualityPreset = "balanced",
    vocab_hints: list[str] | None = None,
) -> TranscriptionResult:
    requested_device = resolve_device(settings)
    model_name = _resolve_model_name(settings, quality_preset, requested_device)
    beam_size = _resolve_beam_size(quality_preset)
    model, actual_device = _load_model_with_fallback(settings, model_name)
    initial_prompt = _build_initial_prompt(vocab_hints or [], language)

    try:
        segments_iter, info = model.transcribe(
            str(audio_path),
            language=language,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 450, "speech_pad_ms": 250},
            beam_size=beam_size,
            condition_on_previous_text=True,
            initial_prompt=initial_prompt,
        )
    except Exception as exc:
        raise TranscriptionError(f"Whisper transcription failed: {exc}") from exc

    segments: list[Segment] = []
    for item in segments_iter:
        text = _normalize_segment_text(item.text)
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

    processed_segments = _postprocess_segments(segments)
    if not processed_segments:
        raise TranscriptionError("Whisper returned no segments")

    detected_language = info.language if info and getattr(info, "language", None) else language
    return TranscriptionResult(
        segments=processed_segments,
        language=detected_language,
        model_name=model_name,
        device=actual_device,
    )
