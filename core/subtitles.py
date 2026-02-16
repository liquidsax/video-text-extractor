from __future__ import annotations

import re
from pathlib import Path

from core.types import Segment


TIMESTAMP_ARROW = "-->"


def parse_timestamp(value: str) -> float:
    clean = value.strip().replace(",", ".")
    parts = clean.split(":")
    if len(parts) != 3:
        raise ValueError(f"Invalid timestamp: {value}")

    hours = int(parts[0])
    minutes = int(parts[1])
    seconds = float(parts[2])
    return hours * 3600 + minutes * 60 + seconds


def parse_srt_text(text: str) -> list[Segment]:
    blocks = re.split(r"\n\s*\n", text.strip(), flags=re.MULTILINE)
    segments: list[Segment] = []

    for block in blocks:
        lines = [line.strip("\ufeff") for line in block.splitlines() if line.strip()]
        if not lines:
            continue

        if TIMESTAMP_ARROW in lines[0]:
            ts_line = lines[0]
            text_start_index = 1
        elif len(lines) >= 2 and TIMESTAMP_ARROW in lines[1]:
            ts_line = lines[1]
            text_start_index = 2
        else:
            continue

        start_raw, end_raw = [item.strip() for item in ts_line.split(TIMESTAMP_ARROW, maxsplit=1)]
        start = parse_timestamp(start_raw)
        end = parse_timestamp(end_raw)

        segment_text = " ".join(lines[text_start_index:]).strip()
        if not segment_text:
            continue

        segments.append(
            Segment(
                index=len(segments) + 1,
                start=start,
                end=end,
                text=segment_text,
            )
        )

    return segments


def parse_vtt_text(text: str) -> list[Segment]:
    lines = text.splitlines()
    segments: list[Segment] = []
    i = 0

    while i < len(lines):
        line = lines[i].strip()

        if not line or line.startswith("WEBVTT") or line.startswith("NOTE"):
            i += 1
            continue

        if TIMESTAMP_ARROW in line:
            ts_line = line
        elif i + 1 < len(lines) and TIMESTAMP_ARROW in lines[i + 1]:
            i += 1
            ts_line = lines[i].strip()
        else:
            i += 1
            continue

        start_raw, end_raw = [item.strip().split(" ")[0] for item in ts_line.split(TIMESTAMP_ARROW, maxsplit=1)]
        start = parse_timestamp(start_raw)
        end = parse_timestamp(end_raw)

        i += 1
        text_lines: list[str] = []
        while i < len(lines) and lines[i].strip():
            text_lines.append(lines[i].strip())
            i += 1

        segment_text = " ".join(text_lines).strip()
        if segment_text:
            segments.append(
                Segment(
                    index=len(segments) + 1,
                    start=start,
                    end=end,
                    text=segment_text,
                )
            )

    return segments


def parse_subtitle_file(path: Path) -> list[Segment]:
    content = path.read_text(encoding="utf-8", errors="ignore")
    suffix = path.suffix.lower()

    if suffix == ".srt":
        return parse_srt_text(content)
    if suffix == ".vtt":
        return parse_vtt_text(content)

    # Try both if extension is unexpected.
    parsed = parse_vtt_text(content)
    if parsed:
        return parsed
    return parse_srt_text(content)
