from __future__ import annotations

import logging
from collections.abc import Callable

from core.config import get_settings
from core.output import write_outputs
from core.subtitles import parse_subtitle_file
from core.transcriber import transcribe_audio
from core.types import PipelineResult, QualityPreset
from core.yt_dlp import (
    choose_subtitle_language,
    download_audio,
    download_subtitles,
    fetch_video_metadata,
    preprocess_audio_for_whisper,
)

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float, str], None]


def run_pipeline(job_id: str, payload: dict, progress: ProgressCallback) -> PipelineResult:
    settings = get_settings()
    job_dir = settings.data_root / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    url: str = payload["url"]
    preferred_langs: list[str] = payload.get("preferred_langs") or ["zh-Hans", "zh", "en"]
    output_formats: list[str] = payload.get("output_formats") or ["txt", "srt", "json"]
    force_whisper: bool = bool(payload.get("force_whisper", False))
    whisper_language: str | None = payload.get("whisper_language")
    quality_preset_raw = payload.get("quality_preset", "balanced")
    quality_preset: QualityPreset = quality_preset_raw if quality_preset_raw in {"fast", "balanced", "accurate"} else "balanced"
    vocab_hints: list[str] = payload.get("vocab_hints") or []

    progress(5.0, "Fetching video metadata")
    metadata = fetch_video_metadata(url, settings)

    subtitle_fallback_reason: str | None = None

    if not force_whisper:
        progress(20.0, "Checking subtitle tracks")
        selected = choose_subtitle_language(metadata, preferred_langs)
        if selected:
            selected_lang, subtitle_source = selected
            try:
                progress(35.0, f"Downloading subtitles ({selected_lang})")
                subtitle_path = download_subtitles(url, job_dir, selected_lang, settings)

                progress(50.0, "Parsing subtitle file")
                subtitle_segments = parse_subtitle_file(subtitle_path)

                if subtitle_segments:
                    progress(80.0, "Rendering output artifacts")
                    artifacts = write_outputs(
                        job_id=job_id,
                        job_dir=job_dir,
                        segments=subtitle_segments,
                        output_formats=output_formats,
                        source="subtitles",
                        language=selected_lang,
                        video_metadata=metadata,
                    )
                    progress(100.0, "Done")
                    metadata["subtitle_source"] = subtitle_source
                    return PipelineResult(
                        source="subtitles",
                        language=selected_lang,
                        artifacts=artifacts,
                        metadata=metadata,
                    )
                subtitle_fallback_reason = "Subtitle file contains no text segments"
            except Exception as exc:
                subtitle_fallback_reason = str(exc)
                logger.warning(
                    "subtitle path failed, fallback to whisper",
                    extra={"job_id": job_id},
                )

    progress(55.0, "Downloading source audio")
    audio_path = download_audio(url, job_dir, settings)

    progress(68.0, "Preprocessing audio for transcription")
    normalized_audio_path = preprocess_audio_for_whisper(audio_path, job_dir, settings)

    progress(75.0, "Running Whisper transcription")
    transcription = transcribe_audio(
        normalized_audio_path,
        settings,
        language=whisper_language,
        quality_preset=quality_preset,
        vocab_hints=vocab_hints,
    )

    progress(90.0, "Rendering output artifacts")
    if subtitle_fallback_reason:
        metadata["subtitle_fallback_reason"] = subtitle_fallback_reason
    metadata["quality_preset"] = quality_preset
    metadata["transcriber_model"] = transcription.model_name
    metadata["transcriber_device"] = transcription.device

    artifacts = write_outputs(
        job_id=job_id,
        job_dir=job_dir,
        segments=transcription.segments,
        output_formats=output_formats,
        source="whisper",
        language=whisper_language or transcription.language,
        video_metadata=metadata,
        transcriber_model=transcription.model_name,
        transcriber_device=transcription.device,
    )

    progress(100.0, "Done")
    return PipelineResult(
        source="whisper",
        language=whisper_language or transcription.language,
        artifacts=artifacts,
        metadata=metadata,
        transcriber_model=transcription.model_name,
        transcriber_device=transcription.device,
    )
