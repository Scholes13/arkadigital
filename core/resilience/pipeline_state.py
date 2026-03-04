"""Pipeline State Manager — tracks multi-step job progress with cleanup.

A content pipeline has ordered steps:
  download → transcribe → clip/generate → stitch → publish

If any step fails, the manager:
  1. Records the failure point and error detail.
  2. Triggers cleanup of artefacts produced by earlier successful steps
     (temp files on disk, objects in MinIO) so nothing "leaks".
  3. Determines if the failure is retryable based on error category.

Retry logic uses exponential backoff with jitter.

Resource impact: one small dict per active job — negligible.
"""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Coroutine

logger = logging.getLogger(__name__)


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ROLLED_BACK = "rolled_back"


class ErrorCategory(str, Enum):
    """Classifies errors to decide retry strategy."""

    TRANSIENT = "transient"        # network timeout, 503 — always retry
    CREDIT_EXHAUSTED = "credit_exhausted"  # no budget left — skip step
    SELECTOR_CHANGED = "selector_changed"  # Playwright UI changed — alert, don't retry
    AUTH_EXPIRED = "auth_expired"  # token/cookie invalid — refresh first
    PERMANENT = "permanent"        # invalid input, 400 — never retry
    UNKNOWN = "unknown"


# Heuristics to classify errors from exception messages
_ERROR_PATTERNS: list[tuple[str, ErrorCategory]] = [
    # Playwright / selector issues (check BEFORE transient — "locator timeout" is selector)
    ("selector", ErrorCategory.SELECTOR_CHANGED),
    ("element not found", ErrorCategory.SELECTOR_CHANGED),
    ("locator", ErrorCategory.SELECTOR_CHANGED),
    ("no such element", ErrorCategory.SELECTOR_CHANGED),
    ("waitforselector", ErrorCategory.SELECTOR_CHANGED),
    # Credit / budget
    ("credit", ErrorCategory.CREDIT_EXHAUSTED),
    ("budget", ErrorCategory.CREDIT_EXHAUSTED),
    ("insufficient", ErrorCategory.CREDIT_EXHAUSTED),
    ("balance", ErrorCategory.CREDIT_EXHAUSTED),
    # Auth issues
    ("auth", ErrorCategory.AUTH_EXPIRED),
    ("token expired", ErrorCategory.AUTH_EXPIRED),
    ("login required", ErrorCategory.AUTH_EXPIRED),
    ("session expired", ErrorCategory.AUTH_EXPIRED),
    ("401", ErrorCategory.AUTH_EXPIRED),
    ("403", ErrorCategory.AUTH_EXPIRED),
    # Transient / network
    ("timeout", ErrorCategory.TRANSIENT),
    ("connection", ErrorCategory.TRANSIENT),
    ("503", ErrorCategory.TRANSIENT),
    ("502", ErrorCategory.TRANSIENT),
    ("429", ErrorCategory.TRANSIENT),
    ("rate limit", ErrorCategory.TRANSIENT),
    # Permanent
    ("invalid", ErrorCategory.PERMANENT),
    ("not found", ErrorCategory.PERMANENT),
    ("404", ErrorCategory.PERMANENT),
    ("unsupported", ErrorCategory.PERMANENT),
]


def classify_error(error_msg: str) -> ErrorCategory:
    """Classify an error message into a retry-relevant category."""
    lower = error_msg.lower()
    for pattern, category in _ERROR_PATTERNS:
        if pattern in lower:
            return category
    return ErrorCategory.UNKNOWN


def is_retryable(category: ErrorCategory) -> bool:
    """Return True if errors of this category should be retried."""
    return category in (ErrorCategory.TRANSIENT, ErrorCategory.UNKNOWN)


def compute_backoff(
    attempt: int,
    base_seconds: float = 2.0,
    max_seconds: float = 300.0,
    jitter: bool = True,
) -> float:
    """Exponential backoff with optional jitter.

    attempt=1 → ~2s, attempt=2 → ~4s, attempt=5 → ~32s, capped at max.
    """
    delay = min(base_seconds * (2 ** (attempt - 1)), max_seconds)
    if jitter:
        delay = delay * (0.5 + random.random())  # 50%-150% of computed delay
    return round(delay, 2)


@dataclass
class StepRecord:
    """State for a single pipeline step."""

    name: str
    status: StepStatus = StepStatus.PENDING
    started_at: float = 0.0
    completed_at: float = 0.0
    attempt: int = 0
    max_retries: int = 3
    error: str | None = None
    error_category: ErrorCategory | None = None
    artefact_paths: list[str] = field(default_factory=list)
    """Paths (local or minio) of outputs produced by this step."""
    metadata: dict[str, Any] = field(default_factory=dict)


# Type alias for cleanup callables
CleanupFn = Callable[[list[str]], Coroutine[Any, Any, None]]


@dataclass
class PipelineState:
    """Full state of a multi-step content pipeline.

    Parameters
    ----------
    job_id : str
        Unique job identifier.
    steps : list[str]
        Ordered step names, e.g. ["download", "transcribe", "clip", "stitch", "publish"].
    cleanup_fn : CleanupFn | None
        Async callable that accepts a list of artefact paths and removes them.
    """

    job_id: str
    steps: list[str] = field(default_factory=list)
    cleanup_fn: CleanupFn | None = None
    _records: dict[str, StepRecord] = field(default_factory=dict, repr=False)
    created_at: float = field(default_factory=time.monotonic)

    def __post_init__(self) -> None:
        for name in self.steps:
            if name not in self._records:
                self._records[name] = StepRecord(name=name)

    # -- step lifecycle ------------------------------------------------------

    def begin_step(self, step_name: str) -> StepRecord:
        """Mark a step as running."""
        rec = self._get(step_name)
        rec.status = StepStatus.RUNNING
        rec.started_at = time.monotonic()
        rec.attempt += 1
        return rec

    def complete_step(
        self, step_name: str, artefact_paths: list[str] | None = None
    ) -> StepRecord:
        """Mark a step as completed, recording output artefacts."""
        rec = self._get(step_name)
        rec.status = StepStatus.COMPLETED
        rec.completed_at = time.monotonic()
        rec.error = None
        rec.error_category = None
        if artefact_paths:
            rec.artefact_paths.extend(artefact_paths)
        return rec

    def fail_step(self, step_name: str, error: str) -> StepRecord:
        """Mark a step as failed, classify the error."""
        rec = self._get(step_name)
        rec.status = StepStatus.FAILED
        rec.completed_at = time.monotonic()
        rec.error = error
        rec.error_category = classify_error(error)

        logger.warning(
            "Pipeline %s step '%s' failed (attempt %d/%d, category=%s): %s",
            self.job_id,
            step_name,
            rec.attempt,
            rec.max_retries,
            rec.error_category.value,
            error,
        )
        return rec

    def should_retry(self, step_name: str) -> bool:
        """Return True if the step should be retried."""
        rec = self._get(step_name)
        if rec.status != StepStatus.FAILED:
            return False
        if rec.attempt >= rec.max_retries:
            return False
        if rec.error_category and not is_retryable(rec.error_category):
            return False
        return True

    def get_retry_delay(self, step_name: str) -> float:
        """Compute backoff delay for next retry."""
        rec = self._get(step_name)
        return compute_backoff(rec.attempt)

    # -- cleanup / rollback --------------------------------------------------

    async def cleanup_completed_steps(self) -> list[str]:
        """Remove artefacts from all completed steps (rollback on pipeline failure).

        Returns the list of paths that were cleaned up.
        """
        all_paths: list[str] = []
        for rec in self._records.values():
            if rec.artefact_paths:
                all_paths.extend(rec.artefact_paths)

        if all_paths and self.cleanup_fn:
            try:
                await self.cleanup_fn(all_paths)
                logger.info(
                    "Pipeline %s: cleaned up %d artefact(s)",
                    self.job_id,
                    len(all_paths),
                )
            except Exception as exc:
                logger.error(
                    "Pipeline %s: cleanup failed for %d artefact(s): %s",
                    self.job_id,
                    len(all_paths),
                    exc,
                )

        # Mark cleaned steps
        for rec in self._records.values():
            if rec.artefact_paths:
                rec.status = StepStatus.ROLLED_BACK
                rec.artefact_paths.clear()

        return all_paths

    # -- introspection -------------------------------------------------------

    @property
    def current_step(self) -> str | None:
        """Name of the currently running step, if any."""
        for name in self.steps:
            rec = self._records.get(name)
            if rec and rec.status == StepStatus.RUNNING:
                return name
        return None

    @property
    def failed_step(self) -> str | None:
        """Name of the first failed step, if any."""
        for name in self.steps:
            rec = self._records.get(name)
            if rec and rec.status == StepStatus.FAILED:
                return name
        return None

    @property
    def is_complete(self) -> bool:
        """True when all steps are completed."""
        return all(
            self._records[n].status == StepStatus.COMPLETED for n in self.steps
        )

    @property
    def is_failed(self) -> bool:
        """True when any step failed and retries are exhausted."""
        for name in self.steps:
            rec = self._records[name]
            if rec.status == StepStatus.FAILED and not self.should_retry(name):
                return True
        return False

    def snapshot(self) -> dict[str, Any]:
        """JSON-serializable state snapshot for monitoring."""
        return {
            "job_id": self.job_id,
            "is_complete": self.is_complete,
            "is_failed": self.is_failed,
            "current_step": self.current_step,
            "failed_step": self.failed_step,
            "steps": {
                name: {
                    "status": rec.status.value,
                    "attempt": rec.attempt,
                    "max_retries": rec.max_retries,
                    "error": rec.error,
                    "error_category": rec.error_category.value
                    if rec.error_category
                    else None,
                    "artefact_count": len(rec.artefact_paths),
                }
                for name, rec in self._records.items()
            },
        }

    # -- internal ------------------------------------------------------------

    def _get(self, step_name: str) -> StepRecord:
        if step_name not in self._records:
            raise ValueError(
                f"Unknown step '{step_name}' for pipeline {self.job_id}. "
                f"Known steps: {self.steps}"
            )
        return self._records[step_name]
