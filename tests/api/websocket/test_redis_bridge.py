import asyncio

import pytest

from apps.api.src.websocket.manager import ConnectionManager


class StubRedisPubSub:
    def __init__(self, messages: list[dict]):
        self._messages = messages
        self.subscribed_channel: str | None = None
        self.closed = False

    async def subscribe(self, channel: str):
        self.subscribed_channel = channel

    async def get_message(self, *, ignore_subscribe_messages: bool, timeout: float):
        if self._messages:
            return self._messages.pop(0)
        await asyncio.sleep(0)
        return None

    async def unsubscribe(self, channel: str):
        self.subscribed_channel = None

    async def close(self):
        self.closed = True


class StubRedisClient:
    def __init__(self, pubsub: StubRedisPubSub):
        self._pubsub = pubsub

    def pubsub(self):
        return self._pubsub


@pytest.mark.asyncio
async def test_run_job_event_bridge_broadcasts_jobs_events(monkeypatch):
    messages = [
        {
            "type": "message",
            "data": b'{"job_id":"job-1","stage":"planning","status":"running","payload":{"progress":0.5}}',
        }
    ]
    pubsub = StubRedisPubSub(messages)
    manager = ConnectionManager()
    sent: list[tuple[str, dict]] = []

    async def fake_broadcast(channel: str, data: dict):
        sent.append((channel, data))
        return 1

    monkeypatch.setattr(manager, "broadcast", fake_broadcast)

    from apps.api.src.websocket.redis_bridge import run_job_event_bridge

    stop_event = asyncio.Event()
    task = asyncio.create_task(
        run_job_event_bridge(
            manager,
            redis_client=StubRedisClient(pubsub),
            stop_event=stop_event,
            poll_interval=0.001,
        )
    )
    await asyncio.sleep(0.01)
    stop_event.set()
    await task

    assert pubsub.closed is True
    assert sent == [
        (
            "jobs",
            {
                "job_id": "job-1",
                "stage": "planning",
                "status": "running",
                "payload": {"progress": 0.5},
            },
        )
    ]
