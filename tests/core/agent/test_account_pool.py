"""Tests for the multi-account OAuth pool."""

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from core.agent.account_pool import (
    AccountHealth,
    AllAccountsExhausted,
    OAuthAccountPool,
    get_account_pool,
    reset_all_pools,
)


# ---------------------------------------------------------------------------
# AccountHealth
# ---------------------------------------------------------------------------


class TestAccountHealth:
    def test_defaults(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        assert h.error_count == 0
        assert h.total_requests == 0
        assert h.is_on_cooldown() is False
        assert h.quota_remaining is None

    def test_record_request(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        h.record_request()
        assert h.total_requests == 1
        assert h.last_used_at is not None

    def test_record_request_resets_errors(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        h.error_count = 3
        h.record_request()
        assert h.error_count == 0

    def test_record_error_starts_cooldown(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        h.record_error(cooldown_seconds=60)
        assert h.error_count == 1
        assert h.is_on_cooldown() is True

    def test_error_exponential_backoff(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        h.record_error(cooldown_seconds=60)
        cd1 = h.cooldown_until
        h.record_error(cooldown_seconds=60)
        cd2 = h.cooldown_until
        # Second error should have a longer cooldown (2x)
        now = time.monotonic()
        assert (cd2 - now) > (cd1 - now)

    def test_error_backoff_capped_at_30_min(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        # Simulate many errors
        for _ in range(20):
            h.record_error(cooldown_seconds=60)
        now = time.monotonic()
        assert (h.cooldown_until - now) <= 1801  # 30 min + small tolerance

    def test_clear_cooldown(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        h.start_cooldown(300)
        assert h.is_on_cooldown() is True
        h.clear_cooldown()
        assert h.is_on_cooldown() is False
        assert h.error_count == 0

    def test_requests_in_window(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        now = time.monotonic()
        h.request_timestamps = [now - 10, now - 5, now - 1]
        assert h.requests_in_window(30) == 3
        assert h.requests_in_window(3) == 1  # only the most recent

    def test_requests_in_window_prunes(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        now = time.monotonic()
        h.request_timestamps = [now - 1000, now - 500, now - 1]
        count = h.requests_in_window(60)
        assert count == 1
        assert len(h.request_timestamps) == 1  # pruned

    def test_is_quota_low_no_data(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        assert h.is_quota_low(0.20) is False

    def test_is_quota_low_healthy(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        h.quota_remaining = 0.80
        h.quota_updated_at = time.monotonic()
        assert h.is_quota_low(0.20) is False

    def test_is_quota_low_below_threshold(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        h.quota_remaining = 0.10
        h.quota_updated_at = time.monotonic()
        assert h.is_quota_low(0.20) is True

    def test_is_quota_low_stale_data(self):
        h = AccountHealth(account_id="a1", provider="antigravity")
        h.quota_remaining = 0.05
        h.quota_updated_at = time.monotonic() - 5000  # stale
        assert h.is_quota_low(0.20, cache_ttl=1800) is False


# ---------------------------------------------------------------------------
# OAuthAccountPool — account management
# ---------------------------------------------------------------------------


class TestPoolManagement:
    def test_add_account(self):
        pool = OAuthAccountPool("antigravity")
        aid = pool.add_account({"email": "user1@gmail.com"})
        assert aid == "user1@gmail.com"
        assert pool.size == 1

    def test_add_multiple_accounts(self):
        pool = OAuthAccountPool("antigravity")
        pool.add_account({"email": "a@g.com"})
        pool.add_account({"email": "b@g.com"})
        pool.add_account({"email": "c@g.com"})
        assert pool.size == 3

    def test_add_account_auto_id(self):
        pool = OAuthAccountPool("antigravity")
        aid = pool.add_account({"refreshToken": "tok"})
        assert aid == "antigravity-0"

    def test_add_account_no_duplicate(self):
        pool = OAuthAccountPool("antigravity")
        pool.add_account({"email": "a@g.com"}, account_id="a@g.com")
        pool.add_account({"email": "a@g.com"}, account_id="a@g.com")
        assert pool.size == 1

    def test_load_accounts(self):
        pool = OAuthAccountPool("codex")
        count = pool.load_accounts([
            {"email": "u1@openai.com", "refresh_token": "t1"},
            {"email": "u2@openai.com", "refresh_token": "t2"},
        ])
        assert count == 2
        assert pool.size == 2

    def test_load_accounts_replaces(self):
        pool = OAuthAccountPool("codex")
        pool.load_accounts([{"email": "old@x.com"}])
        pool.load_accounts([{"email": "new@x.com"}])
        assert pool.size == 1

    def test_remove_account(self):
        pool = OAuthAccountPool("antigravity")
        pool.add_account({"email": "a@g.com"})
        pool.add_account({"email": "b@g.com"})
        removed = pool.remove_account("a@g.com")
        assert removed is True
        assert pool.size == 1

    def test_remove_nonexistent(self):
        pool = OAuthAccountPool("antigravity")
        assert pool.remove_account("nonexistent") is False


# ---------------------------------------------------------------------------
# OAuthAccountPool — pick_account
# ---------------------------------------------------------------------------


class TestPoolPick:
    def test_pick_from_empty_pool(self):
        pool = OAuthAccountPool("antigravity")
        assert pool.pick_account() is None

    def test_pick_single_account(self):
        pool = OAuthAccountPool("antigravity")
        pool.add_account({"email": "a@g.com", "refreshToken": "tok"})
        result = pool.pick_account()
        assert result is not None
        acct, aid = result
        assert aid == "a@g.com"

    def test_round_robin(self):
        pool = OAuthAccountPool("antigravity")
        pool.add_account({"email": "a@g.com"})
        pool.add_account({"email": "b@g.com"})
        pool.add_account({"email": "c@g.com"})

        picks = []
        for _ in range(6):
            result = pool.pick_account()
            assert result is not None
            picks.append(result[1])

        assert picks == ["a@g.com", "b@g.com", "c@g.com", "a@g.com", "b@g.com", "c@g.com"]

    def test_skip_cooldown_account(self):
        pool = OAuthAccountPool("antigravity", cooldown_seconds=300)
        pool.add_account({"email": "a@g.com"})
        pool.add_account({"email": "b@g.com"})

        # Put first account on cooldown
        pool.record_rate_limit("a@g.com")

        result = pool.pick_account()
        assert result is not None
        assert result[1] == "b@g.com"

    def test_skip_quota_low_account(self):
        pool = OAuthAccountPool("antigravity", quota_threshold=0.20)
        pool.add_account({"email": "a@g.com"})
        pool.add_account({"email": "b@g.com"})

        pool.update_quota("a@g.com", 0.10)

        result = pool.pick_account()
        assert result is not None
        assert result[1] == "b@g.com"

    def test_skip_request_cap_account(self):
        pool = OAuthAccountPool("antigravity", max_requests_per_window=2, window_seconds=900)
        pool.add_account({"email": "a@g.com"})
        pool.add_account({"email": "b@g.com"})

        pool.record_success("a@g.com")
        pool.record_success("a@g.com")

        result = pool.pick_account()
        assert result is not None
        assert result[1] == "b@g.com"

    def test_all_exhausted_returns_none(self):
        pool = OAuthAccountPool("antigravity", cooldown_seconds=300)
        pool.add_account({"email": "a@g.com"})
        pool.add_account({"email": "b@g.com"})

        pool.record_rate_limit("a@g.com")
        pool.record_rate_limit("b@g.com")

        assert pool.pick_account() is None

    def test_mixed_health(self):
        """3 accounts: 1 cooldown, 1 capped, 1 healthy → picks healthy."""
        pool = OAuthAccountPool(
            "antigravity",
            max_requests_per_window=2,
            cooldown_seconds=300,
        )
        pool.add_account({"email": "a@g.com"})
        pool.add_account({"email": "b@g.com"})
        pool.add_account({"email": "c@g.com"})

        pool.record_rate_limit("a@g.com")
        pool.record_success("b@g.com")
        pool.record_success("b@g.com")

        result = pool.pick_account()
        assert result is not None
        assert result[1] == "c@g.com"


# ---------------------------------------------------------------------------
# OAuthAccountPool — health updates
# ---------------------------------------------------------------------------


class TestPoolHealth:
    def test_record_success(self):
        pool = OAuthAccountPool("antigravity")
        pool.add_account({"email": "a@g.com"})
        pool.record_success("a@g.com")
        h = pool.get_account_health("a@g.com")
        assert h is not None
        assert h.total_requests == 1
        assert h.error_count == 0

    def test_record_error_cooldown(self):
        pool = OAuthAccountPool("antigravity", cooldown_seconds=60)
        pool.add_account({"email": "a@g.com"})
        pool.record_error("a@g.com")
        h = pool.get_account_health("a@g.com")
        assert h is not None
        assert h.is_on_cooldown() is True

    def test_record_rate_limit(self):
        pool = OAuthAccountPool("antigravity", cooldown_seconds=300)
        pool.add_account({"email": "a@g.com"})
        pool.record_rate_limit("a@g.com")
        h = pool.get_account_health("a@g.com")
        assert h is not None
        assert h.quota_remaining == 0.0
        assert h.is_on_cooldown() is True

    def test_update_quota_healthy(self):
        pool = OAuthAccountPool("antigravity", quota_threshold=0.20)
        pool.add_account({"email": "a@g.com"})
        pool.update_quota("a@g.com", 0.80)
        h = pool.get_account_health("a@g.com")
        assert h is not None
        assert h.quota_remaining == 0.80
        assert h.is_on_cooldown() is False

    def test_update_quota_low_triggers_cooldown(self):
        pool = OAuthAccountPool("antigravity", quota_threshold=0.20, cooldown_seconds=300)
        pool.add_account({"email": "a@g.com"})
        pool.update_quota("a@g.com", 0.10)
        h = pool.get_account_health("a@g.com")
        assert h is not None
        assert h.is_on_cooldown() is True

    def test_clear_cooldown(self):
        pool = OAuthAccountPool("antigravity")
        pool.add_account({"email": "a@g.com"})
        pool.record_rate_limit("a@g.com")
        assert pool.get_account_health("a@g.com").is_on_cooldown() is True
        pool.clear_cooldown("a@g.com")
        assert pool.get_account_health("a@g.com").is_on_cooldown() is False


# ---------------------------------------------------------------------------
# OAuthAccountPool — status / monitoring
# ---------------------------------------------------------------------------


class TestPoolStatus:
    def test_status_empty(self):
        pool = OAuthAccountPool("antigravity")
        status = pool.get_status()
        assert status["provider"] == "antigravity"
        assert status["total_accounts"] == 0
        assert status["healthy_accounts"] == 0

    def test_status_with_accounts(self):
        pool = OAuthAccountPool("antigravity", cooldown_seconds=300)
        pool.add_account({"email": "a@g.com"})
        pool.add_account({"email": "b@g.com"})
        pool.record_rate_limit("a@g.com")

        status = pool.get_status()
        assert status["total_accounts"] == 2
        assert status["healthy_accounts"] == 1
        assert status["exhausted_accounts"] == 1
        assert len(status["accounts"]) == 2

    def test_reset(self):
        pool = OAuthAccountPool("antigravity")
        pool.add_account({"email": "a@g.com"})
        pool.record_rate_limit("a@g.com")
        pool.record_success("a@g.com")

        pool.reset()
        h = pool.get_account_health("a@g.com")
        # total_requests is a lifetime counter — not reset
        assert h.total_requests == 1
        # But health state IS reset
        assert h.is_on_cooldown() is False
        assert h.quota_remaining is None
        assert h.error_count == 0


# ---------------------------------------------------------------------------
# AllAccountsExhausted
# ---------------------------------------------------------------------------


class TestAllAccountsExhausted:
    def test_exception_attributes(self):
        exc = AllAccountsExhausted("antigravity", 10)
        assert exc.provider == "antigravity"
        assert exc.pool_size == 10
        assert "10" in str(exc)
        assert "antigravity" in str(exc)

    def test_is_exception_subclass(self):
        exc = AllAccountsExhausted("codex", 2)
        assert isinstance(exc, Exception)


# ---------------------------------------------------------------------------
# Module-level registry
# ---------------------------------------------------------------------------


class TestPoolRegistry:
    def test_get_account_pool_creates_singleton(self):
        import core.agent.account_pool as mod
        old_pools = mod._pools.copy()
        try:
            mod._pools.clear()
            p1 = get_account_pool("test_provider_1")
            p2 = get_account_pool("test_provider_1")
            assert p1 is p2
        finally:
            mod._pools = old_pools

    def test_get_account_pool_separate_providers(self):
        import core.agent.account_pool as mod
        old_pools = mod._pools.copy()
        try:
            mod._pools.clear()
            p1 = get_account_pool("test_ag")
            p2 = get_account_pool("test_cx")
            assert p1 is not p2
        finally:
            mod._pools = old_pools


# ---------------------------------------------------------------------------
# Integration: 10 Antigravity accounts rotating
# ---------------------------------------------------------------------------


class TestMultiAccountScenario:
    """Simulates a real scenario with many accounts."""

    def test_10_accounts_round_robin(self):
        pool = OAuthAccountPool(
            "antigravity",
            max_requests_per_window=5,
            window_seconds=900,
        )
        for i in range(10):
            pool.add_account({"email": f"user{i}@gmail.com"})

        # 10 picks → each account once
        seen = set()
        for _ in range(10):
            result = pool.pick_account()
            assert result is not None
            seen.add(result[1])

        assert len(seen) == 10

    def test_accounts_exhaust_one_by_one(self):
        pool = OAuthAccountPool(
            "antigravity",
            max_requests_per_window=2,
            window_seconds=900,
            cooldown_seconds=300,
        )
        for i in range(3):
            pool.add_account({"email": f"u{i}@g.com"})

        # Each account can handle 2 requests before cap
        for _ in range(2):
            r = pool.pick_account()
            pool.record_success(r[1])
        for _ in range(2):
            r = pool.pick_account()
            pool.record_success(r[1])
        for _ in range(2):
            r = pool.pick_account()
            pool.record_success(r[1])

        # Now all 3 are capped
        assert pool.pick_account() is None

    def test_mixed_providers_isolation(self):
        ag_pool = OAuthAccountPool("antigravity")
        cx_pool = OAuthAccountPool("codex")

        ag_pool.add_account({"email": "ag@g.com"})
        cx_pool.add_account({"email": "cx@openai.com"})

        ag_pool.record_rate_limit("ag@g.com")

        # Antigravity is exhausted but Codex is fine
        assert ag_pool.pick_account() is None
        assert cx_pool.pick_account() is not None
