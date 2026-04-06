"""Tests for CreditManager."""

import pytest

from core.videogen.adapters.base import BudgetMode
from core.videogen.credit_manager import CreditManager
from core.videogen.models_registry import ModelsRegistry


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------

def _make_account(**overrides) -> dict:
    defaults = {
        "id": 1,
        "provider": "fal",
        "access_layer": "api",
        "account_type": "api_key",
        "account_name": "Test Account",
        "credit_balance": 100.0,
        "credit_unit": "usd",
        "daily_limit": None,
        "daily_used": 0.0,
        "monthly_limit": None,
        "monthly_used": 0.0,
        "models_available": ["wan_2.6"],
        "quality_tier": "standard",
        "priority": 10,
        "status": "active",
    }
    defaults.update(overrides)
    return defaults


class TestCreditSnapshot:
    def setup_method(self):
        self.mgr = CreditManager()

    def test_snapshot_includes_api_accounts(self):
        accounts = [_make_account(account_name="fal.ai Main", credit_balance=50.0)]
        snapshot = self.mgr.get_credit_snapshot(accounts)
        assert "API Accounts" in snapshot
        assert "fal.ai Main" in snapshot
        assert "50.00" in snapshot

    def test_snapshot_includes_oauth_accounts(self):
        accounts = [
            _make_account(
                access_layer="oauth",
                account_name="Pika Pro",
                monthly_limit=2000,
                monthly_used=500,
            )
        ]
        snapshot = self.mgr.get_credit_snapshot(accounts)
        assert "OAuth" in snapshot
        assert "Pika Pro" in snapshot
        assert "500" in snapshot

    def test_snapshot_includes_free_accounts(self):
        accounts = [
            _make_account(
                access_layer="playwright",
                account_name="Kling Free",
                daily_limit=10,
                daily_used=3,
            )
        ]
        snapshot = self.mgr.get_credit_snapshot(accounts)
        assert "Free Tier" in snapshot
        assert "Kling Free" in snapshot

    def test_snapshot_includes_daily_budget(self):
        snapshot = self.mgr.get_credit_snapshot(
            [],
            daily_budget={"total": 50.0, "spent": 25.0, "remaining": 25.0},
        )
        assert "Daily Budget" in snapshot
        assert "$25.00 spent" in snapshot
        assert "$50.00 limit" in snapshot

    def test_snapshot_includes_cost_estimates(self):
        snapshot = self.mgr.get_credit_snapshot([])
        assert "Cost estimates" in snapshot
        assert "wan_2.6" in snapshot

    def test_snapshot_mixed_accounts(self):
        accounts = [
            _make_account(id=1, access_layer="api", account_name="API 1"),
            _make_account(id=2, access_layer="oauth", account_name="OAuth 1"),
            _make_account(id=3, access_layer="playwright", account_name="Free 1"),
        ]
        snapshot = self.mgr.get_credit_snapshot(accounts)
        assert "API Accounts" in snapshot
        assert "OAuth" in snapshot
        assert "Free Tier" in snapshot


class TestDeductCredits:
    def setup_method(self):
        self.mgr = CreditManager()

    def test_deduct_basic(self):
        acc = _make_account(credit_balance=100.0, daily_used=0.0, monthly_used=0.0)
        updated = self.mgr.deduct_credits(acc, 10.0)
        assert updated["credit_balance"] == 90.0
        assert updated["daily_used"] == 10.0
        assert updated["monthly_used"] == 10.0

    def test_deduct_does_not_go_negative(self):
        acc = _make_account(credit_balance=5.0)
        updated = self.mgr.deduct_credits(acc, 10.0)
        assert updated["credit_balance"] == 0.0

    def test_deduct_does_not_mutate_original(self):
        acc = _make_account(credit_balance=100.0)
        self.mgr.deduct_credits(acc, 10.0)
        assert acc["credit_balance"] == 100.0  # original unchanged


class TestDailyBudget:
    def setup_method(self):
        self.mgr = CreditManager()

    def test_within_budget(self):
        budget = {"total": 50.0, "spent": 20.0, "remaining": 30.0}
        assert self.mgr.check_daily_budget(budget, 10.0) is True

    def test_over_budget(self):
        budget = {"total": 50.0, "spent": 48.0, "remaining": 2.0}
        assert self.mgr.check_daily_budget(budget, 5.0) is False

    def test_exact_budget(self):
        budget = {"total": 50.0, "spent": 40.0, "remaining": 10.0}
        assert self.mgr.check_daily_budget(budget, 10.0) is True


class TestEstimateJobCost:
    def setup_method(self):
        self.mgr = CreditManager()

    def test_known_model(self):
        cost = self.mgr.estimate_job_cost("wan_2.6", duration=5, segments=6)
        assert cost is not None
        # wan_2.6 = $0.05/s → 5s = $0.25 → 6 segments = $1.50
        assert cost == pytest.approx(1.50, abs=0.01)

    def test_unknown_model(self):
        cost = self.mgr.estimate_job_cost("nonexistent", duration=5)
        assert cost is None

    def test_single_segment(self):
        cost = self.mgr.estimate_job_cost("kling_3.0", duration=5)
        assert cost is not None
        assert cost == pytest.approx(2.0, abs=0.01)  # $0.40/s * 5s


class TestGetCheapestOption:
    def setup_method(self):
        self.mgr = CreditManager()

    def test_returns_cheapest(self):
        accounts = [
            _make_account(id=1, models_available=["kling_3.0"], credit_balance=100),
            _make_account(id=2, models_available=["wan_2.6"], credit_balance=50),
        ]
        cheapest = self.mgr.get_cheapest_option(accounts)
        assert cheapest is not None
        assert "wan_2.6" in cheapest["models_available"]

    def test_skips_inactive(self):
        accounts = [
            _make_account(id=1, models_available=["wan_2.6"], status="depleted"),
            _make_account(id=2, models_available=["kling_3.0"], status="active"),
        ]
        cheapest = self.mgr.get_cheapest_option(accounts)
        assert cheapest is not None
        assert cheapest["id"] == 2

    def test_no_capable_accounts(self):
        accounts = [
            _make_account(id=1, models_available=["nonexistent_model"]),
        ]
        cheapest = self.mgr.get_cheapest_option(accounts, mode="t2v")
        assert cheapest is None


class TestFilterByBudgetMode:
    def setup_method(self):
        self.mgr = CreditManager()

    def test_free_mode(self):
        accounts = [
            _make_account(id=1, access_layer="api"),
            _make_account(id=2, access_layer="oauth"),
            _make_account(id=3, access_layer="playwright"),
        ]
        result = self.mgr.filter_by_budget_mode(accounts, BudgetMode.FREE)
        assert len(result) == 2
        layers = {a["access_layer"] for a in result}
        assert "api" not in layers

    def test_premium_mode(self):
        accounts = [
            _make_account(id=1, quality_tier="premium"),
            _make_account(id=2, quality_tier="standard"),
            _make_account(id=3, quality_tier="budget"),
        ]
        result = self.mgr.filter_by_budget_mode(accounts, BudgetMode.PREMIUM)
        assert len(result) == 1
        assert result[0]["quality_tier"] == "premium"

    def test_budget_mode(self):
        accounts = [
            _make_account(id=1, quality_tier="premium"),
            _make_account(id=2, quality_tier="standard"),
            _make_account(id=3, quality_tier="budget"),
        ]
        result = self.mgr.filter_by_budget_mode(accounts, BudgetMode.BUDGET)
        assert len(result) == 2


class TestCheckSufficientCredits:
    def setup_method(self):
        self.mgr = CreditManager()

    def test_api_sufficient(self):
        acc = _make_account(access_layer="api", credit_balance=10.0)
        assert self.mgr.check_sufficient_credits(acc, 5.0) is True

    def test_api_insufficient(self):
        acc = _make_account(access_layer="api", credit_balance=2.0)
        assert self.mgr.check_sufficient_credits(acc, 5.0) is False

    def test_oauth_within_limit(self):
        acc = _make_account(
            access_layer="oauth", monthly_limit=100, monthly_used=50
        )
        assert self.mgr.check_sufficient_credits(acc, 0) is True

    def test_oauth_over_limit(self):
        acc = _make_account(
            access_layer="oauth", monthly_limit=100, monthly_used=100
        )
        assert self.mgr.check_sufficient_credits(acc, 0) is False

    def test_playwright_within_daily(self):
        acc = _make_account(
            access_layer="playwright", daily_limit=10, daily_used=5
        )
        assert self.mgr.check_sufficient_credits(acc, 0) is True

    def test_playwright_over_daily(self):
        acc = _make_account(
            access_layer="playwright", daily_limit=10, daily_used=10
        )
        assert self.mgr.check_sufficient_credits(acc, 0) is False

    def test_playwright_no_limit(self):
        acc = _make_account(access_layer="playwright", daily_limit=None)
        assert self.mgr.check_sufficient_credits(acc, 0) is True

    def test_playwright_with_explicit_credit_balance_respects_estimated_cost(self):
        acc = _make_account(
            access_layer="playwright",
            daily_limit=None,
            credit_balance=0.0,
        )
        assert self.mgr.check_sufficient_credits(acc, 5.0) is False

    def test_standard_budget_treats_tier1_as_premium(self):
        accounts = [
            _make_account(id=1, quality_tier="tier1"),
            _make_account(id=2, quality_tier="budget"),
        ]

        result = self.mgr.filter_by_budget_mode(accounts, BudgetMode.STANDARD)

        assert [account["id"] for account in result] == [1]
