"""Tests for AccountPool."""

import pytest

from core.videogen.account_pool import AccountPool, LAYER_PRIORITY
from core.videogen.adapters.base import BaseAdapter


def _make_account(**overrides) -> dict:
    defaults = {
        "id": 1,
        "provider": "kling",
        "aggregator": "fal",
        "access_layer": "api",
        "account_type": "api_key",
        "account_name": "Test Account",
        "credentials": "test-api-key",
        "credit_balance": 100.0,
        "credit_unit": "usd",
        "daily_limit": None,
        "daily_used": 0.0,
        "monthly_limit": None,
        "monthly_used": 0.0,
        "models_available": ["kling_3.0"],
        "quality_tier": "standard",
        "priority": 10,
        "status": "active",
    }
    defaults.update(overrides)
    return defaults


class TestAccountPoolLoading:
    def test_load_accounts(self):
        pool = AccountPool()
        count = pool.load_accounts([
            _make_account(id=1),
            _make_account(id=2, account_name="Second"),
        ])
        assert count == 2
        assert len(pool.get_all_accounts()) == 2

    def test_add_account(self):
        pool = AccountPool()
        pool.add_account(_make_account(id=1))
        assert pool.get_account("1") is not None

    def test_skip_accounts_without_id(self):
        pool = AccountPool()
        count = pool.load_accounts([{"provider": "test"}])  # no id
        assert count == 0


class TestAccountPoolAdapter:
    def test_get_adapter_for_fal_account(self):
        pool = AccountPool()
        pool.add_account(_make_account(
            id=1,
            aggregator="fal",
            access_layer="api",
            credentials="fal-test-key",
            models_available=["kling_3.0"],
        ))
        adapter = pool.get_adapter("1")
        assert adapter is not None
        assert isinstance(adapter, BaseAdapter)
        assert adapter.provider == "fal"

    def test_get_adapter_for_piapi(self):
        pool = AccountPool()
        pool.add_account(_make_account(
            id=2,
            aggregator="piapi",
            access_layer="api",
            credentials="piapi-key",
            models_available=["kling_3.0"],
        ))
        adapter = pool.get_adapter("2")
        assert adapter is not None
        assert adapter.provider == "piapi"

    def test_get_adapter_for_direct_runway(self):
        pool = AccountPool()
        pool.add_account(_make_account(
            id=3,
            provider="runway",
            aggregator=None,
            access_layer="api",
            credentials="runway-key",
            models_available=["runway_gen4"],
        ))
        adapter = pool.get_adapter("3")
        assert adapter is not None
        assert adapter.provider == "runway"

    def test_get_adapter_nonexistent(self):
        pool = AccountPool()
        assert pool.get_adapter("999") is None

    def test_adapter_cached(self):
        pool = AccountPool()
        pool.add_account(_make_account(
            id=1, aggregator="fal", credentials="key",
            models_available=["wan_2.6"],
        ))
        a1 = pool.get_adapter("1")
        a2 = pool.get_adapter("1")
        assert a1 is a2  # same instance


class TestAccountPoolActiveAccounts:
    def test_filters_inactive(self):
        pool = AccountPool()
        pool.load_accounts([
            _make_account(id=1, status="active"),
            _make_account(id=2, status="depleted"),
            _make_account(id=3, status="banned"),
        ])
        active = pool.get_active_accounts()
        assert len(active) == 1
        assert active[0]["id"] == 1

    def test_filters_depleted(self):
        pool = AccountPool()
        pool.load_accounts([
            _make_account(id=1, status="active"),
            _make_account(id=2, status="active"),
        ])
        pool.mark_depleted("2")
        active = pool.get_active_accounts()
        assert len(active) == 1

    def test_filters_rate_limited(self):
        pool = AccountPool()
        pool.load_accounts([_make_account(id=1, status="active")])
        pool.mark_rate_limited("1", retry_after_seconds=3600)
        active = pool.get_active_accounts()
        assert len(active) == 0


class TestAccountPoolForModel:
    def test_get_accounts_for_model(self):
        pool = AccountPool()
        pool.load_accounts([
            _make_account(id=1, models_available=["kling_3.0", "sora_2"]),
            _make_account(id=2, models_available=["wan_2.6"]),
        ])
        results = pool.get_accounts_for_model("kling_3.0")
        assert len(results) == 1
        assert results[0]["id"] == 1

    def test_no_accounts_for_model(self):
        pool = AccountPool()
        pool.load_accounts([_make_account(id=1, models_available=["wan_2.6"])])
        assert pool.get_accounts_for_model("nonexistent") == []


class TestAccountPoolState:
    def test_mark_and_reactivate(self):
        pool = AccountPool()
        pool.add_account(_make_account(id=1, status="active"))
        pool.mark_depleted("1")
        assert not pool.is_available("1")
        pool.mark_active("1")
        assert pool.is_available("1")

    def test_is_available_missing_account(self):
        pool = AccountPool()
        assert not pool.is_available("999")


class TestAccountPoolSorting:
    def test_sort_by_layer_priority(self):
        pool = AccountPool()
        accounts = [
            _make_account(id=1, access_layer="playwright", priority=1),
            _make_account(id=2, access_layer="api", priority=1),
            _make_account(id=3, access_layer="oauth", priority=1),
        ]
        sorted_accs = pool.sort_by_priority(accounts)
        layers = [a["access_layer"] for a in sorted_accs]
        assert layers == ["api", "oauth", "playwright"]

    def test_sort_within_same_layer_by_priority(self):
        pool = AccountPool()
        accounts = [
            _make_account(id=1, access_layer="api", priority=20),
            _make_account(id=2, access_layer="api", priority=5),
            _make_account(id=3, access_layer="api", priority=10),
        ]
        sorted_accs = pool.sort_by_priority(accounts)
        priorities = [a["priority"] for a in sorted_accs]
        assert priorities == [5, 10, 20]

    def test_sort_within_same_priority_by_credits(self):
        pool = AccountPool()
        accounts = [
            _make_account(id=1, access_layer="api", priority=10, credit_balance=50),
            _make_account(id=2, access_layer="api", priority=10, credit_balance=200),
        ]
        sorted_accs = pool.sort_by_priority(accounts)
        # Higher balance should come first (negated in sort)
        assert sorted_accs[0]["credit_balance"] == 200


class TestParseCredentials:
    def test_email_password(self):
        result = AccountPool._parse_credentials("user@test.com:mypass123")
        assert result["email"] == "user@test.com"
        assert result["password"] == "mypass123"

    def test_password_with_colon(self):
        result = AccountPool._parse_credentials("user@test.com:pass:with:colons")
        assert result["email"] == "user@test.com"
        assert result["password"] == "pass:with:colons"

    def test_no_separator(self):
        result = AccountPool._parse_credentials("just-an-api-key")
        assert result["email"] == "just-an-api-key"
        assert result["password"] == ""
