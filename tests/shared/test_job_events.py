"""Tests for Redis-backed job status event helpers."""

from __future__ import annotations

import json

import pytest

from shared.job_events import (
    JOB_EVENTS_CHANNEL,
    default_progress_for_status,
    publish_job_event,
)


def test_default_progress_for_status():
    assert default_progress_for_status("pending") == 0.0
    assert default_progress_for_status("processing") == 50.0
    assert default_progress_for_status("completed") == 100.0
    assert default_progress_for_status("failed") == 100.0
    assert default_progress_for_status("unknown") == 0.0


@pytest.mark.asyncio
async def test_publish_job_event_publishes_json_payload(monkeypatch):
    calls: list[tuple[str, str]] = []

    class _DummyRedis:
        async def publish(self, channel: str, payload: str) -> int:
            calls.append((channel, payload))
            return 1

    monkeypatch.setattr("shared.job_events.redis_client", _DummyRedis())

    payload = await publish_job_event(
        job_id=7,
        status="processing",
        job_type="clip",
        source="worker",
    )

    assert payload["job_id"] == "7"
    assert payload["status"] == "processing"
    assert payload["type"] == "clip"
    assert payload["progress"] == 50.0
    assert payload["correlation_id"] == "job-7"
    assert calls and calls[0][0] == JOB_EVENTS_CHANNEL
    raw = json.loads(calls[0][1])
    assert raw["job_id"] == "7"
    assert raw["status"] == "processing"
    assert raw["correlation_id"] == "job-7"


@pytest.mark.asyncio
async def test_publish_job_event_swallow_redis_errors(monkeypatch):
    class _BrokenRedis:
        async def publish(self, channel: str, payload: str) -> int:
            raise RuntimeError("redis down")

    monkeypatch.setattr("shared.job_events.redis_client", _BrokenRedis())

    payload = await publish_job_event(
        job_id=9,
        status="failed",
        job_type="generate",
        error_message="broker down",
    )

    assert payload["job_id"] == "9"
    assert payload["status"] == "failed"
    assert payload["error_message"] == "broker down"
    assert payload["correlation_id"] == "job-9"
