from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")

    app_name: str = "Video Text Extractor"
    api_key: str = "change-this-key"
    redis_url: str = "redis://localhost:6379/0"

    data_root: Path = Path(__file__).resolve().parents[1] / "data" / "jobs"

    queue_default: str = "jobs"
    queue_high: str = "jobs_high"

    max_retries: int = 2
    retry_base_seconds: int = 5
    job_timeout_seconds: int = 7200
    queue_orphan_grace_seconds: int = 20

    ytdlp_bin: str = "yt-dlp"
    ffmpeg_bin: str = "ffmpeg"

    whisper_model: str = "small"
    whisper_device: str = "auto"
    whisper_cpu_compute_type: str = "int8"
    whisper_gpu_compute_type: str = "float16"
    whisper_gpu_fallback_compute_type: str = "int8_float16"
    whisper_cpu_balanced_model: str = "medium"
    whisper_gpu_balanced_model: str = "medium"
    whisper_accurate_model: str = "large-v3"

    audio_target_sample_rate: int = 16000
    audio_filter_chain: str = "highpass=f=80,lowpass=f=7600,loudnorm=I=-16:TP=-1.5:LRA=11"

    run_profile: str = "cpu"

    log_level: str = "INFO"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.data_root.mkdir(parents=True, exist_ok=True)
    return settings
