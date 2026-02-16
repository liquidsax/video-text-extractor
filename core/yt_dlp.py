from __future__ import annotations

import json
import subprocess
from pathlib import Path

from core.config import Settings
from core.errors import ExternalCommandError, SubtitleNotFoundError


def run_command(args: list[str], cwd: Path | None = None) -> str:
    proc = subprocess.run(
        args,
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        stderr = proc.stderr.strip() or "Unknown error"
        raise ExternalCommandError(f"Command failed: {' '.join(args)} | {stderr}", code="YT_DLP_FAILED")
    return proc.stdout


def fetch_video_metadata(url: str, settings: Settings) -> dict:
    output = run_command(
        [
            settings.ytdlp_bin,
            "--skip-download",
            "--dump-single-json",
            "--no-warnings",
            url,
        ]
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
    )

    return _pick_subtitle_file(job_dir, lang)


def download_audio(url: str, job_dir: Path, settings: Settings) -> Path:
    run_command(
        [
            settings.ytdlp_bin,
            "-f",
            "ba",
            "--extract-audio",
            "--audio-format",
            "mp3",
            "-o",
            str(job_dir / "audio.%(ext)s"),
            url,
        ],
        cwd=job_dir,
    )

    candidates = sorted(job_dir.glob("audio.*"))
    if not candidates:
        raise ExternalCommandError("Audio download finished but no audio file was found", code="AUDIO_NOT_FOUND")

    return candidates[0]
