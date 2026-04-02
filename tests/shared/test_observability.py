"""Tests for structured observability helpers."""

from __future__ import annotations

import json
import logging

from shared.observability import job_correlation_id, log_event


def test_job_correlation_id():
    assert job_correlation_id(123) == "job-123"
    assert job_correlation_id("abc") == "job-abc"


def test_log_event_includes_correlation_id(caplog):
    logger = logging.getLogger("tests.observability")

    with caplog.at_level(logging.INFO):
        log_event(
            logger,
            "job.status.changed",
            level="info",
            job_id=77,
            status="processing",
            source="worker",
        )

    assert caplog.records
    payload = json.loads(caplog.records[-1].message)
    assert payload["event"] == "job.status.changed"
    assert payload["job_id"] == 77
    assert payload["status"] == "processing"
    assert payload["source"] == "worker"
    assert payload["correlation_id"] == "job-77"
