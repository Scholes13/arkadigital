"""Circuit Breaker for Playwright automation.

Tracks consecutive failures per operation (upload, scrape, etc).
When failures exceed a threshold, the circuit "opens" — calls are
rejected instantly without hitting the browser, avoiding cascading
resource waste.  After a cooldown period the circuit becomes
"half-open" and allows one probe call through.

Also provides an alert callback hook so operators can be notified
(webhook, log, Redis pub/sub) when a circuit opens.

Resource impact: pure in-memory counters — effectively zero overhead.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Coroutine

logger = logging.getLogger(__name__)


class CircuitState(str, Enum):
    CLOSED = "closed"        # healthy — calls go through
    OPEN = "open"            # broken — calls rejected
    HALF_OPEN = "half_open"  # probing — one call allowed


@dataclass
class CircuitStats:
    """Counters for a single circuit."""

    consecutive_failures: int = 0
    total_failures: int = 0
    total_successes: int = 0
    last_failure_time: float = 0.0
    last_failure_error: str = ""
    opened_at: float = 0.0


AlertCallback = Callable[[str, CircuitState, CircuitStats], Coroutine[Any, Any, None]]


class CircuitBreaker:
    """Generic async circuit breaker.

    Parameters
    ----------
    name : str
        Human-readable name (e.g. ``"tiktok_upload"``).
    failure_threshold : int
        Consecutive failures before the circuit opens. Default ``5``.
    cooldown_seconds : float
        Seconds before an open circuit becomes half-open. Default ``300`` (5 min).
    alert_callback : AlertCallback | None
        Async callable ``(name, new_state, stats)`` invoked on state transitions.
    """

    def __init__(
        self,
        name: str,
        failure_threshold: int = 5,
        cooldown_seconds: float = 300,
        alert_callback: AlertCallback | None = None,
    ) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._alert_callback = alert_callback
        self._state = CircuitState.CLOSED
        self._stats = CircuitStats()

    # -- public API ----------------------------------------------------------

    @property
    def state(self) -> CircuitState:
        """Current state, accounting for automatic half-open transition."""
        if self._state == CircuitState.OPEN:
            elapsed = time.monotonic() - self._stats.opened_at
            if elapsed >= self.cooldown_seconds:
                self._state = CircuitState.HALF_OPEN
        return self._state

    @property
    def stats(self) -> CircuitStats:
        return self._stats

    def is_call_allowed(self) -> bool:
        """Return True if a call should be attempted."""
        return self.state in (CircuitState.CLOSED, CircuitState.HALF_OPEN)

    async def record_success(self) -> None:
        """Record a successful call — resets consecutive counter, closes circuit."""
        self._stats.consecutive_failures = 0
        self._stats.total_successes += 1
        if self._state != CircuitState.CLOSED:
            old = self._state
            self._state = CircuitState.CLOSED
            logger.info("Circuit '%s' closed (recovered) after %s", self.name, old)
            await self._notify(CircuitState.CLOSED)

    async def record_failure(self, error: str = "") -> None:
        """Record a failed call — may trip the circuit open."""
        now = time.monotonic()
        self._stats.consecutive_failures += 1
        self._stats.total_failures += 1
        self._stats.last_failure_time = now
        self._stats.last_failure_error = error

        if (
            self._state == CircuitState.CLOSED
            and self._stats.consecutive_failures >= self.failure_threshold
        ):
            self._state = CircuitState.OPEN
            self._stats.opened_at = now
            logger.warning(
                "Circuit '%s' OPENED after %d consecutive failures. "
                "Last error: %s",
                self.name,
                self._stats.consecutive_failures,
                error,
            )
            await self._notify(CircuitState.OPEN)

        elif self._state == CircuitState.HALF_OPEN:
            # Probe failed — reopen
            self._state = CircuitState.OPEN
            self._stats.opened_at = now
            logger.warning(
                "Circuit '%s' re-opened (probe failed): %s", self.name, error
            )
            await self._notify(CircuitState.OPEN)

    def reset(self) -> None:
        """Manually reset the circuit to closed."""
        self._state = CircuitState.CLOSED
        self._stats = CircuitStats()

    def snapshot(self) -> dict[str, Any]:
        """JSON-serializable snapshot for monitoring endpoints."""
        return {
            "name": self.name,
            "state": self.state.value,
            "consecutive_failures": self._stats.consecutive_failures,
            "total_failures": self._stats.total_failures,
            "total_successes": self._stats.total_successes,
            "last_failure_error": self._stats.last_failure_error,
            "failure_threshold": self.failure_threshold,
            "cooldown_seconds": self.cooldown_seconds,
        }

    # -- internal ------------------------------------------------------------

    async def _notify(self, new_state: CircuitState) -> None:
        if self._alert_callback:
            try:
                await self._alert_callback(self.name, new_state, self._stats)
            except Exception as exc:
                logger.error(
                    "Circuit alert callback failed for '%s': %s", self.name, exc
                )


class CircuitBreakerRegistry:
    """Central registry for all circuit breakers.

    Provides a single place to query health status of all
    Playwright-backed operations.
    """

    def __init__(self) -> None:
        self._breakers: dict[str, CircuitBreaker] = {}

    def register(self, breaker: CircuitBreaker) -> None:
        self._breakers[breaker.name] = breaker

    def get(self, name: str) -> CircuitBreaker | None:
        return self._breakers.get(name)

    def get_or_create(
        self,
        name: str,
        failure_threshold: int = 5,
        cooldown_seconds: float = 300,
        alert_callback: AlertCallback | None = None,
    ) -> CircuitBreaker:
        if name not in self._breakers:
            self._breakers[name] = CircuitBreaker(
                name=name,
                failure_threshold=failure_threshold,
                cooldown_seconds=cooldown_seconds,
                alert_callback=alert_callback,
            )
        return self._breakers[name]

    def all_snapshots(self) -> list[dict[str, Any]]:
        """Return snapshots for all registered breakers."""
        return [b.snapshot() for b in self._breakers.values()]

    def any_open(self) -> bool:
        """Return True if any circuit is open."""
        return any(b.state == CircuitState.OPEN for b in self._breakers.values())

    def reset_all(self) -> None:
        for b in self._breakers.values():
            b.reset()


# Module-level singleton — shared across the process
registry = CircuitBreakerRegistry()
