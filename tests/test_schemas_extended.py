from pydantic import ValidationError

from core.schemas import CreateJobRequest


def test_create_job_request_defaults_include_quality_preset() -> None:
    payload = CreateJobRequest(url="https://example.com/video")
    assert payload.quality_preset == "balanced"
    assert payload.vocab_hints == []


def test_vocab_hints_are_trimmed_and_deduplicated() -> None:
    payload = CreateJobRequest(
        url="https://example.com/video",
        vocab_hints=[" LoRA ", "", "LoRA", "推理加速", "推理加速"],
    )
    assert payload.vocab_hints == ["LoRA", "推理加速"]


def test_quality_preset_validation_rejects_invalid_value() -> None:
    try:
        CreateJobRequest(url="https://example.com/video", quality_preset="ultra")
    except ValidationError:
        return
    raise AssertionError("quality_preset='ultra' should fail validation")
