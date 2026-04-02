"""Tests for shared logging setup."""

from __future__ import annotations

import json
import logging

from shared.logging_setup import JsonFormatter, configure_logging


def test_json_formatter_merges_structured_message():
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="arka.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='{"event":"job.enqueue.succeeded","job_id":1,"correlation_id":"job-1"}',
        args=(),
        exc_info=None,
    )
    output = formatter.format(record)
    payload = json.loads(output)

    assert payload["logger"] == "arka.test"
    assert payload["level"] == "INFO"
    assert payload["event"] == "job.enqueue.succeeded"
    assert payload["job_id"] == 1
    assert payload["correlation_id"] == "job-1"


def test_configure_logging_writes_to_file(tmp_path):
    log_file = tmp_path / "app.log"
    configure_logging(level="INFO", json_logs=True, log_file=str(log_file), force=True)

    logger = logging.getLogger("tests.logging")
    logger.info('{"event":"hello","job_id":3}')

    text = log_file.read_text(encoding="utf-8")
    payload = json.loads(text.strip())
    assert payload["event"] == "hello"
    assert payload["job_id"] == 3
