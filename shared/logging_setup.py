"""Minimal central logging setup for API and worker processes."""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

from shared.config import settings


class JsonFormatter(logging.Formatter):
    """JSON line formatter.

    If message is already a JSON object string, merge it into the output.
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
        }

        message = record.getMessage()
        merged = False
        if message.startswith("{") and message.endswith("}"):
            try:
                obj = json.loads(message)
                if isinstance(obj, dict):
                    payload.update(obj)
                    merged = True
            except json.JSONDecodeError:
                merged = False

        if not merged:
            payload["message"] = message

        return json.dumps(payload, default=str)


def configure_logging(
    *,
    level: str | None = None,
    json_logs: bool | None = None,
    log_file: str | None = None,
    force: bool = False,
) -> None:
    """Configure root logging once per process."""
    root = logging.getLogger()
    if root.handlers and not force:
        return

    log_level = (level or settings.LOG_LEVEL).upper()
    use_json = settings.LOG_JSON if json_logs is None else json_logs
    out_file = settings.LOG_FILE if log_file is None else log_file

    formatter: logging.Formatter
    if use_json:
        formatter = JsonFormatter()
    else:
        formatter = logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")

    handlers: list[logging.Handler] = []
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    handlers.append(stream_handler)

    if out_file:
        path = Path(out_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(path, encoding="utf-8")
        file_handler.setFormatter(formatter)
        handlers.append(file_handler)

    logging.basicConfig(level=log_level, handlers=handlers, force=True)
