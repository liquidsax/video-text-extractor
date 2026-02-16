from __future__ import annotations

import json
from pathlib import Path

from core.types import Segment


def format_srt_timestamp(seconds: float) -> str:
    ms_total = int(round(seconds * 1000))
    hours = ms_total // 3_600_000
    minutes = (ms_total % 3_600_000) // 60_000
    secs = (ms_total % 60_000) // 1000
    ms = ms_total % 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{ms:03d}"


def render_txt(segments: list[Segment]) -> str:
    return "\n".join(segment.text for segment in segments)


def render_srt(segments: list[Segment]) -> str:
    lines: list[str] = []
    for idx, segment in enumerate(segments, start=1):
        lines.extend(
            [
                str(idx),
                f"{format_srt_timestamp(segment.start)} --> {format_srt_timestamp(segment.end)}",
                segment.text,
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def write_outputs(
    *,
    job_id: str,
    job_dir: Path,
    segments: list[Segment],
    output_formats: list[str],
    source: str,
    language: str | None,
    video_metadata: dict,
    transcriber_model: str | None = None,
    transcriber_device: str | None = None,
) -> dict[str, str]:
    artifacts: dict[str, str] = {}

    if "txt" in output_formats:
        txt_path = job_dir / "result.txt"
        txt_path.write_text(render_txt(segments), encoding="utf-8")
        artifacts["txt"] = str(txt_path.resolve())

    if "srt" in output_formats:
        srt_path = job_dir / "result.srt"
        srt_path.write_text(render_srt(segments), encoding="utf-8")
        artifacts["srt"] = str(srt_path.resolve())

    if "json" in output_formats:
        json_path = job_dir / "result.json"
        payload = {
            "job_id": job_id,
            "source": source,
            "language": language,
            "transcriber_model": transcriber_model,
            "transcriber_device": transcriber_device,
            "segment_count": len(segments),
            "video": {
                "id": video_metadata.get("id"),
                "title": video_metadata.get("title"),
                "duration": video_metadata.get("duration"),
                "uploader": video_metadata.get("uploader"),
                "webpage_url": video_metadata.get("webpage_url"),
            },
            "metadata": {
                key: value
                for key, value in video_metadata.items()
                if key
                not in {
                    "id",
                    "title",
                    "duration",
                    "uploader",
                    "webpage_url",
                }
            },
            "segments": [
                {
                    "index": segment.index,
                    "start": segment.start,
                    "end": segment.end,
                    "text": segment.text,
                }
                for segment in segments
            ],
        }
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        artifacts["json"] = str(json_path.resolve())

    return artifacts
