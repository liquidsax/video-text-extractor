from pathlib import Path

from core.output import write_outputs
from core.types import Segment


def test_write_outputs_creates_requested_files(tmp_path: Path) -> None:
    segments = [
        Segment(index=1, start=0.0, end=1.0, text="hello"),
        Segment(index=2, start=1.2, end=2.0, text="world"),
    ]

    artifacts = write_outputs(
        job_id="job-1",
        job_dir=tmp_path,
        segments=segments,
        output_formats=["txt", "srt", "json"],
        source="subtitles",
        language="en",
        video_metadata={"id": "x1", "title": "demo", "duration": 2},
    )

    assert set(artifacts.keys()) == {"txt", "srt", "json"}
    for path_value in artifacts.values():
        assert Path(path_value).exists()
