import pytest

from core.config import Settings
from core.errors import TranscriptionError
import core.transcriber as transcriber


def test_transcriber_import_failure_maps_to_stable_error(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    def raise_missing_module(_name: str):
        raise ModuleNotFoundError("No module named 'requests'")

    monkeypatch.setattr(transcriber.importlib, "import_module", raise_missing_module)
    transcriber._get_whisper_model_class.cache_clear()
    transcriber._get_model_cached.cache_clear()

    with pytest.raises(TranscriptionError) as exc:
        transcriber.transcribe_audio(tmp_path / "audio.mp3", Settings())

    assert exc.value.code == "TRANSCRIBER_IMPORT_FAILED"
