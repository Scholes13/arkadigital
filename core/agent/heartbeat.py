"""Heartbeat System — periodic checklist-driven health checks.

Parses a Markdown checklist (HEARTBEAT.md) and runs through each item,
asking the LLM whether it needs attention, then dispatching actions.

Designed to run every 30 minutes via Celery Beat.
"""

from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)


class CheckStatus(str, Enum):
    PENDING = "pending"
    OK = "ok"
    NEEDS_ACTION = "needs_action"
    ERROR = "error"
    SKIPPED = "skipped"


@dataclass
class CheckItem:
    """A single checklist item from HEARTBEAT.md."""

    text: str
    status: CheckStatus = CheckStatus.PENDING
    result: str = ""
    action_taken: str = ""


@dataclass
class HeartbeatResult:
    """Result of a full heartbeat run."""

    items: list[CheckItem] = field(default_factory=list)
    started_at: float = 0.0
    finished_at: float = 0.0
    total_actions: int = 0

    @property
    def duration(self) -> float:
        if self.finished_at and self.started_at:
            return self.finished_at - self.started_at
        return 0.0

    @property
    def summary(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for item in self.items:
            counts[item.status.value] = counts.get(item.status.value, 0) + 1
        counts["total"] = len(self.items)
        counts["total_actions"] = self.total_actions
        return counts


class HeartbeatChecker:
    """Runs the heartbeat checklist.

    Usage::

        checker = HeartbeatChecker()
        items = checker.parse_checklist("config/HEARTBEAT.md")
        result = await checker.run_heartbeat()
    """

    def __init__(
        self,
        checklist_path: str = "config/HEARTBEAT.md",
        check_fn: Callable[[str], Awaitable[dict[str, Any]]] | None = None,
        action_fn: Callable[[str, str], Awaitable[str]] | None = None,
    ) -> None:
        """
        Args:
            checklist_path: Path to HEARTBEAT.md.
            check_fn: Async callable that evaluates a checklist item.
                       Returns {"needs_action": bool, "details": str}.
            action_fn: Async callable that takes (item_text, details) and
                       executes a corrective action. Returns action description.
        """
        self._checklist_path = checklist_path
        self._check_fn = check_fn or self._default_check
        self._action_fn = action_fn or self._default_action
        self._items: list[str] = []

    def parse_checklist(self, path: str | None = None) -> list[str]:
        """Parse a Markdown checklist file and return item texts.

        Supports both checked and unchecked items:
            - [ ] item text
            - [x] item text
        """
        filepath = path or self._checklist_path

        if not os.path.isfile(filepath):
            logger.warning("Checklist file not found: %s", filepath)
            return []

        items = []
        pattern = re.compile(r"^-\s+\[[ xX]\]\s+(.+)$")

        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                match = pattern.match(line.strip())
                if match:
                    items.append(match.group(1).strip())

        self._items = items
        return items

    async def run_heartbeat(
        self,
        checklist_path: str | None = None,
    ) -> HeartbeatResult:
        """Run the full heartbeat: parse → check each item → act if needed."""
        result = HeartbeatResult(started_at=time.time())

        items = self.parse_checklist(checklist_path)
        if not items:
            result.finished_at = time.time()
            return result

        for item_text in items:
            check_item = CheckItem(text=item_text)

            try:
                # Check if this item needs attention
                check_result = await self._check_fn(item_text)
                needs_action = check_result.get("needs_action", False)
                details = check_result.get("details", "")

                if needs_action:
                    check_item.status = CheckStatus.NEEDS_ACTION
                    check_item.result = details

                    # Execute corrective action
                    try:
                        action_desc = await self._action_fn(item_text, details)
                        check_item.action_taken = action_desc
                        result.total_actions += 1
                    except Exception as exc:
                        check_item.status = CheckStatus.ERROR
                        check_item.action_taken = f"Action failed: {exc}"
                        logger.error("Heartbeat action failed for '%s': %s", item_text, exc)
                else:
                    check_item.status = CheckStatus.OK
                    check_item.result = details

            except Exception as exc:
                check_item.status = CheckStatus.ERROR
                check_item.result = f"Check failed: {exc}"
                logger.error("Heartbeat check failed for '%s': %s", item_text, exc)

            result.items.append(check_item)

        result.finished_at = time.time()
        return result

    async def check_single(self, item_text: str) -> CheckItem:
        """Check a single item without running the full heartbeat."""
        check_item = CheckItem(text=item_text)
        try:
            check_result = await self._check_fn(item_text)
            needs_action = check_result.get("needs_action", False)
            if needs_action:
                check_item.status = CheckStatus.NEEDS_ACTION
                check_item.result = check_result.get("details", "")
            else:
                check_item.status = CheckStatus.OK
                check_item.result = check_result.get("details", "")
        except Exception as exc:
            check_item.status = CheckStatus.ERROR
            check_item.result = str(exc)
        return check_item

    def get_items(self) -> list[str]:
        """Return the currently loaded checklist items."""
        return self._items.copy()

    # -- defaults ------------------------------------------------------------

    @staticmethod
    async def _default_check(item_text: str) -> dict[str, Any]:
        """Default check: everything is OK."""
        return {"needs_action": False, "details": "No issues detected"}

    @staticmethod
    async def _default_action(item_text: str, details: str) -> str:
        """Default action: log only."""
        return f"Logged: {item_text} — {details}"
