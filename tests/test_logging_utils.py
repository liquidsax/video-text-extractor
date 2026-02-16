import json
import logging
import sys

from core.logging_utils import JsonFormatter


def test_json_formatter_includes_traceback_when_exc_info_present() -> None:
    formatter = JsonFormatter()

    try:
        raise RuntimeError("boom")
    except RuntimeError:
        record = logging.LogRecord(
            name="test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=10,
            msg="failed",
            args=(),
            exc_info=sys.exc_info(),
        )

    payload = json.loads(formatter.format(record))
    assert payload["message"] == "failed"
    assert payload["exc_type"] == "RuntimeError"
    assert "boom" in payload["exc_message"]
    assert "RuntimeError" in payload["traceback"]
