from __future__ import annotations

import logging
from typing import Any


def log_event(
    logger: logging.Logger,
    event_name: str,
    *,
    level: str = "info",
    **fields: Any,
) -> None:
    log_method = getattr(logger, level, logger.info)
    payload = ", ".join(f"{key}={value!r}" for key, value in sorted(fields.items()))
    message = event_name if not payload else f"{event_name} | {payload}"
    log_method(message)
