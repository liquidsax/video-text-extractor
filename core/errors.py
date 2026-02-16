from __future__ import annotations


class PipelineError(Exception):
    def __init__(self, message: str, code: str = "PIPELINE_ERROR") -> None:
        super().__init__(message)
        self.code = code


class ExternalCommandError(PipelineError):
    def __init__(self, message: str, code: str = "COMMAND_FAILED") -> None:
        super().__init__(message=message, code=code)


class SubtitleNotFoundError(PipelineError):
    def __init__(self, message: str = "No subtitle tracks available") -> None:
        super().__init__(message=message, code="SUBTITLE_NOT_FOUND")


class TranscriptionError(PipelineError):
    def __init__(self, message: str, code: str = "TRANSCRIPTION_FAILED") -> None:
        super().__init__(message=message, code=code)
