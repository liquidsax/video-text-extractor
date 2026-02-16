from __future__ import annotations

import json
import subprocess
from pathlib import Path

from core.config import Settings
from core.errors import ExternalCommandError, SubtitleNotFoundError


def run_command(args: list[str], cwd: Path | None = None, error_code: str = "COMMAND_FAILED") -> str:
    proc = subprocess.run(
        args,
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        stderr = proc.stderr.strip() or "Unknown error"
        raise ExternalCommandError(f"Command failed: {' '.join(args)} | {stderr}", code=error_code)
    return proc.stdout


def fetch_video_metadata(url: str, settings: Settings) -> dict:
    output = run_command(
        [
            settings.ytdlp_bin,
            "--skip-download",
            "--dump-single-json",
            "--no-warnings",
            url,
        ],
        error_code="YT_DLP_FAILED",
    )

    try:
        return json.loads(output)
    except json.JSONDecodeError as exc:
        raise ExternalCommandError(f"Invalid yt-dlp metadata response: {exc}", code="YT_DLP_PARSE_FAILED") from exc


def _normalize_lang(lang: str) -> str:
    return lang.lower().replace("_", "-")


def choose_subtitle_language(metadata: dict, preferred_langs: list[str]) -> tuple[str, str] | None:
    subtitles = metadata.get("subtitles") or {}
    automatic = metadata.get("automatic_captions") or {}

    normalized_prefs = [_normalize_lang(item) for item in preferred_langs]

    best_candidate: tuple[int, int, str, str] | None = None

    def consider(pool: dict, source: str) -> None:
        nonlocal best_candidate
        for lang in pool.keys():
            normalized = _normalize_lang(lang)
            for idx, pref in enumerate(normalized_prefs):
                if normalized == pref:
                    score = (idx, 0, lang, source)
                elif normalized.startswith(pref):
                    score = (idx, 1, lang, source)
                else:
                    continue

                if best_candidate is None or score < best_candidate:
                    best_candidate = score

    consider(subtitles, "manual")
    consider(automatic, "automatic")

    if best_candidate:
        return best_candidate[2], best_candidate[3]

    # Fallback to first available subtitle if preferred ones are missing.
    if subtitles:
        lang = next(iter(subtitles.keys()))
        return lang, "manual"
    if automatic:
        lang = next(iter(automatic.keys()))
        return lang, "automatic"

    return None


def _pick_subtitle_file(job_dir: Path, lang: str) -> Path:
    candidates = sorted(job_dir.glob("subtitle*"))
    if not candidates:
        raise SubtitleNotFoundError("Subtitle download completed but no subtitle files were created")

    preferred: list[Path] = []
    fallback: list[Path] = []
    lang_lower = lang.lower()

    for path in candidates:
        name = path.name.lower()
        if path.suffix.lower() not in {".vtt", ".srt"}:
            continue
        if lang_lower in name:
            preferred.append(path)
        else:
            fallback.append(path)

    ordered = preferred + fallback
    if not ordered:
        raise SubtitleNotFoundError("Subtitle files exist but no .vtt/.srt file was found")

    ordered.sort(key=lambda p: (0 if p.suffix.lower() == ".vtt" else 1, p.name))
    return ordered[0]


def download_subtitles(url: str, job_dir: Path, lang: str, settings: Settings) -> Path:
    run_command(
        [
            settings.ytdlp_bin,
            "--skip-download",
            "--write-subs",
            "--write-auto-sub",
            "--sub-lang",
            lang,
            "--sub-format",
            "vtt/srt/best",
            "-o",
            str(job_dir / "subtitle.%(ext)s"),
            url,
        ],
        cwd=job_dir,
        error_code="YT_DLP_FAILED",
    )

    return _pick_subtitle_file(job_dir, lang)


def download_audio(url: str, job_dir: Path, settings: Settings) -> Path:
    run_command(
        [
            settings.ytdlp_bin,
            "-f",
            "ba/best",
            "--no-playlist",
            "-o",
            str(job_dir / "audio_raw.%(ext)s"),
            url,
        ],
        cwd=job_dir,
        error_code="YT_DLP_FAILED",
    )

    candidates = sorted(path for path in job_dir.glob("audio_raw.*") if path.suffix.lower() != ".part")
    if not candidates:
        raise ExternalCommandError("Audio download finished but no audio file was found", code="AUDIO_NOT_FOUND")

    candidates.sort(key=lambda path: path.stat().st_size, reverse=True)
    return candidates[0]


def preprocess_audio_for_whisper(audio_path: Path, job_dir: Path, settings: Settings) -> Path:
    target_path = job_dir / "audio_whisper.wav"
    run_command(
        [
            settings.ffmpeg_bin,
            "-y",
            "-i",
            str(audio_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(settings.audio_target_sample_rate),
            "-af",
            settings.audio_filter_chain,
            str(target_path),
        ],
        cwd=job_dir,
        error_code="FFMPEG_PREPROCESS_FAILED",
    )
    if not target_path.exists():
        raise ExternalCommandError("ffmpeg preprocessing finished but output WAV is missing", code="AUDIO_PREPROCESS_FAILED")
    return target_path
