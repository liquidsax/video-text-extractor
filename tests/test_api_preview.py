import json
from pathlib import Path

from fastapi.testclient import TestClient

import api.main as main_mod


class _FakeStore:
    def __init__(self, status: str, txt_path: Path | None, json_path: Path | None) -> None:
        self._status = status
        self._txt_path = txt_path
        self._json_path = json_path

    def get_job(self, _job_id: str) -> dict:
        return {
            "job_id": "job-1",
            "status": self._status,
            "source": "whisper",
            "language": "zh",
            "queue_health": "ok",
            "progress": 100.0,
            "message": "Completed",
            "error_code": None,
            "error_message": None,
            "created_at": "2026-02-16T00:00:00+00:00",
            "updated_at": "2026-02-16T00:00:01+00:00",
            "artifacts": {},
        }

    def get_artifact_path(self, _job_id: str, fmt: str) -> Path | None:
        if fmt == "txt":
            return self._txt_path
        if fmt == "json":
            return self._json_path
        return None


def test_preview_success(monkeypatch, tmp_path: Path) -> None:
    txt = tmp_path / "result.txt"
    txt.write_text("第一行\n第二行", encoding="utf-8")
    js = tmp_path / "result.json"
    js.write_text(
        json.dumps(
            {
                "source": "whisper",
                "language": "zh",
                "video": {"webpage_url": "https://www.bilibili.com/video/BV1x"},
                "segments": [{"index": 1, "start": 0.0, "end": 1.0, "text": "第一行"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(main_mod, "store", _FakeStore("succeeded", txt, js))

    client = TestClient(main_mod.app)
    resp = client.get("/v1/jobs/job-1/preview", headers={"X-API-Key": main_mod.settings.api_key})

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["plain_text"] == "第一行\n第二行"
    assert payload["video_url"] == "https://www.bilibili.com/video/BV1x"
    assert len(payload["segments"]) == 1


def test_preview_rejects_non_succeeded_job(monkeypatch) -> None:
    monkeypatch.setattr(main_mod, "store", _FakeStore("running", None, None))
    client = TestClient(main_mod.app)
    resp = client.get("/v1/jobs/job-1/preview", headers={"X-API-Key": main_mod.settings.api_key})
    assert resp.status_code == 409
