"""Multi-account pool for OAuth LLM providers.

Manages multiple accounts per provider (Antigravity, Codex, GitHub Copilot)
with per-account quota tracking and automatic rotation.

Example: 10 Antigravity accounts, 2 Codex accounts, 3 GitHub Copilot accounts.
The pool picks the best available account for each request, transparently
rotating across accounts and skipping exhausted/cooldown ones.

Key design decisions
~~~~~~~~~~~~~~~~~~~~
- **Per-account quota** — Each account has its own
  :class:`~core.agent.oauth_providers.AntigravityQuotaTracker`-style
  counters so that limits are isolated.
- **Round-robin with health check** — Accounts are tried in order but
  exhausted / cooldown / errored accounts are skipped.
- **Automatic refresh** — Tokens are refreshed lazily on first use or
  when expired.
- **Thread-safe for asyncio** — No threads needed; all calls are awaited
  on the event loop.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Per-account health tracking
# ---------------------------------------------------------------------------

@dataclass
class AccountHealth:
    """Tracks health / quota for a single OAuth account.

    Fields
    ------
    account_id : str
        A human-readable identifier (e.g. email, "ag-0", "codex-1").
    provider : str
        ``"antigravity"`` | ``"codex"`` | ``"github_copilot"``.
    request_timestamps : list[float]
        Monotonic timestamps of recent requests (sliding window).
    error_count : int
        Consecutive errors for this account.
    cooldown_until : float
        Monotonic time until which the account should be skipped.
    quota_remaining : float | None
        Last-known remaining quota fraction (0.0–1.0).
    quota_updated_at : float | None
        Monotonic time when ``quota_remaining`` was last updated.
    total_requests : int
        Lifetime request count (for stats).
    last_used_at : float | None
        Monotonic time of last successful request.
    """

    account_id: str
    provider: str
    request_timestamps: list[float] = field(default_factory=list)
    error_count: int = 0
    cooldown_until: float = 0.0
    quota_remaining: float | None = None
    quota_updated_at: float | None = None
    total_requests: int = 0
    last_used_at: float | None = None

    def is_on_cooldown(self, now: float | None = None) -> bool:
        now = now or time.monotonic()
        return now < self.cooldown_until

    def start_cooldown(self, seconds: int, now: float | None = None) -> None:
        now = now or time.monotonic()
        self.cooldown_until = now + seconds

    def clear_cooldown(self) -> None:
        self.cooldown_until = 0.0
        self.error_count = 0

    def record_request(self, now: float | None = None) -> None:
        now = now or time.monotonic()
        self.request_timestamps.append(now)
        self.total_requests += 1
        self.last_used_at = now
        self.error_count = 0  # reset on success

    def record_error(self, cooldown_seconds: int = 60) -> None:
        self.error_count += 1
        # Exponential back-off: 60s, 120s, 240s, … capped at 30 min
        backoff = min(cooldown_seconds * (2 ** (self.error_count - 1)), 1800)
        self.start_cooldown(int(backoff))

    def requests_in_window(self, window_seconds: int, now: float | None = None) -> int:
        now = now or time.monotonic()
        cutoff = now - window_seconds
        # Prune in-place
        self.request_timestamps = [t for t in self.request_timestamps if t > cutoff]
        return len(self.request_timestamps)

    def is_quota_low(self, threshold: float, cache_ttl: float = 1800.0) -> bool:
        """Return ``True`` if cached quota is below *threshold*.

        Returns ``False`` (= healthy) if no quota data or data is stale.
        """
        if self.quota_remaining is None or self.quota_updated_at is None:
            return False
        if time.monotonic() - self.quota_updated_at > cache_ttl:
            return False  # stale → optimistic
        return self.quota_remaining <= threshold


# ---------------------------------------------------------------------------
# Account pool
# ---------------------------------------------------------------------------


class OAuthAccountPool:
    """Multi-account pool for a single provider type.

    Parameters
    ----------
    provider : str
        ``"antigravity"`` | ``"codex"`` | ``"github_copilot"``.
    max_requests_per_window : int
        Per-account request cap in the sliding window.
    window_seconds : int
        Sliding window size.
    cooldown_seconds : int
        Default cooldown after quota hit.
    quota_threshold : float
        Auto-skip when remaining quota ≤ this fraction.
    """

    def __init__(
        self,
        provider: str,
        *,
        max_requests_per_window: int = 50,
        window_seconds: int = 900,
        cooldown_seconds: int = 300,
        quota_threshold: float = 0.20,
    ) -> None:
        self.provider = provider
        self.max_requests_per_window = max_requests_per_window
        self.window_seconds = window_seconds
        self.cooldown_seconds = cooldown_seconds
        self.quota_threshold = quota_threshold

        # Ordered list of account data dicts (raw from storage)
        self._accounts: list[dict[str, Any]] = []
        # account_id → AccountHealth
        self._health: dict[str, AccountHealth] = {}
        # Round-robin pointer
        self._next_index: int = 0

    # -- account management --------------------------------------------------

    @property
    def size(self) -> int:
        """Number of accounts in the pool."""
        return len(self._accounts)

    def add_account(self, account_data: dict[str, Any], account_id: str | None = None) -> str:
        """Add an account to the pool.

        Parameters
        ----------
        account_data : dict
            Raw account dict (as stored in accounts.json).
        account_id : str, optional
            Human-readable ID.  Auto-generated if not provided.

        Returns
        -------
        str
            The account_id assigned.
        """
        if account_id is None:
            account_id = (
                account_data.get("email")
                or account_data.get("account_id")
                or f"{self.provider}-{len(self._accounts)}"
            )
        # Avoid duplicates
        if account_id in self._health:
            # Update data in-place
            for i, a in enumerate(self._accounts):
                if a.get("_pool_id") == account_id:
                    account_data["_pool_id"] = account_id
                    self._accounts[i] = account_data
                    return account_id
        account_data["_pool_id"] = account_id
        self._accounts.append(account_data)
        self._health[account_id] = AccountHealth(
            account_id=account_id,
            provider=self.provider,
        )
        logger.info(
            "Account pool [%s]: added %s (total: %d)",
            self.provider,
            account_id,
            len(self._accounts),
        )
        return account_id

    def load_accounts(self, accounts: list[dict[str, Any]]) -> int:
        """Load a batch of accounts (replaces existing).

        Returns the number of accounts loaded.
        """
        self._accounts.clear()
        self._health.clear()
        self._next_index = 0
        for i, acct in enumerate(accounts):
            aid = (
                acct.get("email")
                or acct.get("account_id")
                or f"{self.provider}-{i}"
            )
            self.add_account(acct, account_id=aid)
        return len(self._accounts)

    def remove_account(self, account_id: str) -> bool:
        """Remove an account from the pool."""
        self._health.pop(account_id, None)
        before = len(self._accounts)
        self._accounts = [
            a for a in self._accounts if a.get("_pool_id") != account_id
        ]
        removed = len(self._accounts) < before
        if removed:
            self._next_index = min(self._next_index, max(0, len(self._accounts) - 1))
            logger.info("Account pool [%s]: removed %s", self.provider, account_id)
        return removed

    # -- account selection ---------------------------------------------------

    def pick_account(self, model: str | None = None) -> tuple[dict[str, Any], str] | None:
        """Pick the next healthy account via round-robin.

        Tries each account at most once.  Returns ``None`` if all are
        exhausted / on cooldown.

        Parameters
        ----------
        model : str, optional
            Model name for per-model quota checks (future use).

        Returns
        -------
        (account_data, account_id) or None
        """
        n = len(self._accounts)
        if n == 0:
            return None

        now = time.monotonic()
        start = self._next_index

        for _ in range(n):
            idx = self._next_index % n
            self._next_index = (self._next_index + 1) % n

            acct = self._accounts[idx]
            aid = acct.get("_pool_id", f"{self.provider}-{idx}")
            health = self._health.get(aid)

            if health is None:
                health = AccountHealth(account_id=aid, provider=self.provider)
                self._health[aid] = health

            # Skip if on cooldown
            if health.is_on_cooldown(now):
                logger.debug(
                    "Account pool [%s]: skipping %s (cooldown %.0fs remaining)",
                    self.provider,
                    aid,
                    health.cooldown_until - now,
                )
                continue

            # Skip if quota is low
            if health.is_quota_low(self.quota_threshold):
                logger.debug(
                    "Account pool [%s]: skipping %s (quota %.0f%% ≤ %.0f%%)",
                    self.provider,
                    aid,
                    (health.quota_remaining or 0) * 100,
                    self.quota_threshold * 100,
                )
                continue

            # Skip if local request cap hit
            count = health.requests_in_window(self.window_seconds, now)
            if count >= self.max_requests_per_window:
                logger.debug(
                    "Account pool [%s]: skipping %s (%d/%d requests in window)",
                    self.provider,
                    aid,
                    count,
                    self.max_requests_per_window,
                )
                continue

            return acct, aid

        logger.warning(
            "Account pool [%s]: ALL %d accounts exhausted / on cooldown",
            self.provider,
            n,
        )
        return None

    # -- health updates ------------------------------------------------------

    def record_success(self, account_id: str) -> None:
        """Record a successful request for an account."""
        health = self._health.get(account_id)
        if health:
            health.record_request()

    def record_error(self, account_id: str, cooldown_seconds: int | None = None) -> None:
        """Record an error for an account (triggers exponential cooldown)."""
        health = self._health.get(account_id)
        if health:
            health.record_error(cooldown_seconds or self.cooldown_seconds)
            logger.warning(
                "Account pool [%s]: %s error #%d → cooldown %.0fs",
                self.provider,
                account_id,
                health.error_count,
                health.cooldown_until - time.monotonic(),
            )

    def record_rate_limit(self, account_id: str) -> None:
        """Record a 429 rate-limit for an account → immediate cooldown."""
        health = self._health.get(account_id)
        if health:
            health.quota_remaining = 0.0
            health.quota_updated_at = time.monotonic()
            health.start_cooldown(self.cooldown_seconds)
            logger.warning(
                "Account pool [%s]: %s rate-limited → cooldown %ds",
                self.provider,
                account_id,
                self.cooldown_seconds,
            )

    def update_quota(self, account_id: str, remaining_fraction: float) -> None:
        """Update cached quota for an account."""
        health = self._health.get(account_id)
        if health:
            health.quota_remaining = remaining_fraction
            health.quota_updated_at = time.monotonic()
            if remaining_fraction <= self.quota_threshold:
                health.start_cooldown(self.cooldown_seconds)
                logger.warning(
                    "Account pool [%s]: %s quota LOW (%.0f%%) → cooldown %ds",
                    self.provider,
                    account_id,
                    remaining_fraction * 100,
                    self.cooldown_seconds,
                )

    def clear_cooldown(self, account_id: str) -> None:
        """Manually clear cooldown for an account."""
        health = self._health.get(account_id)
        if health:
            health.clear_cooldown()

    # -- status / monitoring -------------------------------------------------

    def get_status(self) -> dict[str, Any]:
        """Return a summary status dict for monitoring."""
        now = time.monotonic()
        accounts_status = []
        for acct in self._accounts:
            aid = acct.get("_pool_id", "?")
            health = self._health.get(aid)
            if health is None:
                continue
            accounts_status.append({
                "account_id": aid,
                "requests_in_window": health.requests_in_window(self.window_seconds, now),
                "total_requests": health.total_requests,
                "error_count": health.error_count,
                "on_cooldown": health.is_on_cooldown(now),
                "cooldown_remaining": max(0, int(health.cooldown_until - now)) if health.is_on_cooldown(now) else 0,
                "quota_remaining": health.quota_remaining,
                "quota_low": health.is_quota_low(self.quota_threshold),
            })

        healthy = sum(1 for s in accounts_status if not s["on_cooldown"] and not s["quota_low"])
        return {
            "provider": self.provider,
            "total_accounts": len(self._accounts),
            "healthy_accounts": healthy,
            "exhausted_accounts": len(self._accounts) - healthy,
            "accounts": accounts_status,
        }

    def get_account_health(self, account_id: str) -> AccountHealth | None:
        """Get health data for a specific account."""
        return self._health.get(account_id)

    def reset(self) -> None:
        """Reset all health tracking (keeps accounts)."""
        for health in self._health.values():
            health.request_timestamps.clear()
            health.error_count = 0
            health.cooldown_until = 0.0
            health.quota_remaining = None
            health.quota_updated_at = None
        self._next_index = 0


# ---------------------------------------------------------------------------
# All-providers-exhausted exception
# ---------------------------------------------------------------------------


class AllAccountsExhausted(Exception):
    """Raised when all accounts in a pool are on cooldown / exhausted.

    Caught by the Brain's fallback loop to try the next provider tier.
    """

    def __init__(self, provider: str, pool_size: int) -> None:
        self.provider = provider
        self.pool_size = pool_size
        super().__init__(
            f"All {pool_size} {provider} accounts exhausted or on cooldown. "
            f"Auto-switching to next provider."
        )


# ---------------------------------------------------------------------------
# Module-level pool registry  (singleton per provider)
# ---------------------------------------------------------------------------

_pools: dict[str, OAuthAccountPool] = {}


def get_account_pool(
    provider: str,
    *,
    max_requests_per_window: int = 50,
    window_seconds: int = 900,
    cooldown_seconds: int = 300,
    quota_threshold: float = 0.20,
) -> OAuthAccountPool:
    """Get (or create) the account pool for a provider.

    Parameters
    ----------
    provider : str
        ``"antigravity"`` | ``"codex"`` | ``"github_copilot"``.

    Returns
    -------
    OAuthAccountPool
    """
    if provider not in _pools:
        _pools[provider] = OAuthAccountPool(
            provider,
            max_requests_per_window=max_requests_per_window,
            window_seconds=window_seconds,
            cooldown_seconds=cooldown_seconds,
            quota_threshold=quota_threshold,
        )
    return _pools[provider]


def get_all_pool_status() -> dict[str, Any]:
    """Get status of all registered account pools."""
    return {name: pool.get_status() for name, pool in _pools.items()}


def reset_all_pools() -> None:
    """Reset all pool health tracking (for testing)."""
    for pool in _pools.values():
        pool.reset()
