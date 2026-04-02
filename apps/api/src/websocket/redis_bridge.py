"""Redis pub/sub bridge for forwarding worker job events to WebSocket clients."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from shared.job_events import JOB_EVENTS_CHANNEL
from shared.observability import log_event
from shared.redis_client import redis_client

logger = logging.getLogger(__name__)


def decode_job_event_payload(raw_payload: Any) -> dict[str, Any] | None:
    """Decode a Redis pub/sub payload into a validated job event dict."""
    payload = raw_payload
    if isinstance(payload, bytes):
        payload = payload.decode("utf-8", errors="ignore")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            return None

    if not isinstance(payload, dict):
        return None
    if not payload.get("job_id") or not payload.get("status") or not payload.get("type"):
        return None
    return payload


async def forward_job_event(manager: Any, payload: dict[str, Any]) -> bool:
    """Forward a validated payload to the jobs WebSocket channel."""
    parsed = decode_job_event_payload(payload)
    if parsed is None:
        return False
    await manager.broadcast("jobs", parsed)
    log_event(
        logger,
        "ws.job_event.forwarded",
        level="info",
        job_id=parsed.get("job_id"),
        status=parsed.get("status"),
        job_type=parsed.get("type"),
        source=parsed.get("source"),
        correlation_id=parsed.get("correlation_id"),
        channel="jobs",
    )
    return True


async def run_job_event_bridge(
    manager: Any,
    *,
    stop_event: asyncio.Event | None = None,
    retry_delay_seconds: float = 2.0,
    poll_timeout_seconds: float = 1.0,
) -> None:
    """Continuously forward Redis job events into the WebSocket jobs channel."""
    local_stop = stop_event or asyncio.Event()

    while not local_stop.is_set():
        pubsub = None
        try:
            pubsub = redis_client.pubsub()
            await pubsub.subscribe(JOB_EVENTS_CHANNEL)
            log_event(
                logger,
                "ws.job_event.bridge_subscribed",
                level="info",
                channel=JOB_EVENTS_CHANNEL,
            )

            while not local_stop.is_set():
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=poll_timeout_seconds,
                )
                if not message:
                    await asyncio.sleep(0.05)
                    continue

                payload = decode_job_event_payload(message.get("data"))
                if payload is None:
                    continue
                await forward_job_event(manager, payload)

        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log_event(
                logger,
                "ws.job_event.bridge_error",
                level="warning",
                channel=JOB_EVENTS_CHANNEL,
                error=str(exc),
            )
            if not local_stop.is_set():
                await asyncio.sleep(retry_delay_seconds)
        finally:
            if pubsub is not None:
                try:
                    await pubsub.unsubscribe(JOB_EVENTS_CHANNEL)
                except Exception:  # noqa: BLE001
                    pass
                try:
                    if hasattr(pubsub, "aclose"):
                        await pubsub.aclose()
                    else:
                        await pubsub.close()
                except Exception:  # noqa: BLE001
                    pass
