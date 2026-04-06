from __future__ import annotations

import asyncio
import logging
from typing import Any

from apps.api.src.websocket.manager import ConnectionManager
from shared.job_events import JOB_EVENTS_CHANNEL, parse_job_event
from shared.redis_client import redis_client

logger = logging.getLogger(__name__)


async def run_job_event_bridge(
    manager: ConnectionManager,
    *,
    redis_client: Any = redis_client,
    stop_event: asyncio.Event | None = None,
    channel: str = JOB_EVENTS_CHANNEL,
    poll_interval: float = 0.1,
) -> None:
    pubsub = redis_client.pubsub()
    await pubsub.subscribe(channel)
    try:
        while stop_event is None or not stop_event.is_set():
            message = await pubsub.get_message(
                ignore_subscribe_messages=True,
                timeout=poll_interval,
            )
            if not message:
                await asyncio.sleep(poll_interval)
                continue

            if message.get("type") != "message":
                continue

            try:
                payload = parse_job_event(message.get("data", ""))
            except Exception as exc:  # noqa: BLE001
                logger.warning("Skipping malformed job event: %s", exc)
                continue

            await manager.broadcast("jobs", payload)
    finally:
        try:
            await pubsub.unsubscribe(channel)
        finally:
            await pubsub.close()
