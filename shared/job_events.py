from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

from shared.redis_client import redis_client

JOB_EVENTS_CHANNEL = "arka:jobs:events"


@dataclass(slots=True)
class JobEvent:
    job_id: str
    status: str
    stage: str = ""
    job_type: str = ""
    source: str = ""
    error_message: str | None = None
    output_path: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    payload: dict[str, Any] = field(default_factory=dict)

    def to_message(self) -> str:
        return json.dumps(asdict(self))


def parse_job_event(raw: str | bytes | dict[str, Any]) -> dict[str, Any]:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    if isinstance(raw, str):
        return json.loads(raw)
    if isinstance(raw, dict):
        return raw
    raise TypeError(f"Unsupported job event payload type: {type(raw)!r}")


async def publish_job_event(
    *,
    job_id: str | int,
    status: str,
    job_type: str = "",
    source: str = "",
    stage: str = "",
    error_message: str | None = None,
    output_path: str | None = None,
    metadata: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
    channel: str = JOB_EVENTS_CHANNEL,
    client: Any = None,
) -> int:
    event = JobEvent(
        job_id=str(job_id),
        status=status,
        stage=stage,
        job_type=job_type,
        source=source,
        error_message=error_message,
        output_path=output_path,
        metadata=metadata or {},
        payload=payload or {},
    )
    publisher = client or redis_client
    return await publisher.publish(channel, event.to_message())
