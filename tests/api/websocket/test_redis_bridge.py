"""Tests for Redis pub/sub bridge into WebSocket broadcasts."""

from __future__ import annotations

import pytest

from apps.api.src.websocket.redis_bridge import decode_job_event_payload, forward_job_event


class _DummyManager:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def broadcast(self, channel: str, data: dict) -> int:
        self.calls.append((channel, data))
        return 1


def test_decode_job_event_payload_from_json_string():
    payload = decode_job_event_payload('{"job_id":"1","status":"processing","type":"clip"}')
    assert payload == {"job_id": "1", "status": "processing", "type": "clip"}


def test_decode_job_event_payload_rejects_invalid_payload():
    assert decode_job_event_payload("{bad-json") is None
    assert decode_job_event_payload(123) is None
    assert decode_job_event_payload({"status": "processing"}) is None


@pytest.mark.asyncio
async def test_forward_job_event_broadcasts_jobs_channel():
    mgr = _DummyManager()
    ok = await forward_job_event(
        mgr,
        {"job_id": "1", "status": "completed", "type": "clip"},
    )
    assert ok is True
    assert mgr.calls == [
        ("jobs", {"job_id": "1", "status": "completed", "type": "clip"})
    ]


@pytest.mark.asyncio
async def test_forward_job_event_rejects_invalid_payload():
    mgr = _DummyManager()
    ok = await forward_job_event(mgr, {"status": "completed"})
    assert ok is False
    assert mgr.calls == []
