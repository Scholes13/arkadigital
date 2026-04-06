"""Tests for VideoGenRouter."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from core.videogen.adapters.base import (
    BaseAdapter,
    BudgetMode,
    GenerationMode,
    GenerationRequest,
    GenerationResult,
    CreditInfo,
)
from core.videogen.account_pool import AccountPool
from core.videogen.credit_manager import CreditManager
from core.videogen.models_registry import ModelsRegistry
from core.videogen.router import VideoGenRouter, RouteCandidate


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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


def _make_request(**overrides) -> GenerationRequest:
    defaults = {
        "prompt": "test video",
        "mode": GenerationMode.T2V,
        "duration": 5,
    }
    defaults.update(overrides)
    return GenerationRequest(**defaults)


def _build_router(accounts: list[dict]) -> VideoGenRouter:
    """Build a router pre-loaded with accounts."""
    pool = AccountPool()
    pool.load_accounts(accounts)
    return VideoGenRouter(pool=pool)


# ---------------------------------------------------------------------------
# Test: candidate selection
# ---------------------------------------------------------------------------

class TestSelectCandidates:
    def test_returns_candidates_for_capable_model(self):
        router = _build_router([
            _make_account(id=1, models_available=["kling_3.0"]),
        ])
        request = _make_request()
        candidates = router.select_candidates(request)
        assert len(candidates) >= 1
        assert candidates[0].model == "kling_3.0"

    def test_skips_inactive_accounts(self):
        router = _build_router([
            _make_account(id=1, models_available=["kling_3.0"], status="depleted"),
        ])
        candidates = router.select_candidates(_make_request())
        assert len(candidates) == 0

    def test_skips_accounts_without_matching_model(self):
        router = _build_router([
            _make_account(id=1, models_available=["nonexistent_model"]),
        ])
        candidates = router.select_candidates(_make_request())
        assert len(candidates) == 0

    def test_skips_accounts_with_insufficient_credits(self):
        router = _build_router([
            _make_account(
                id=1,
                models_available=["kling_3.0"],
                credit_balance=0.0,
            ),
        ])
        candidates = router.select_candidates(_make_request())
        assert len(candidates) == 0

    def test_sorts_api_before_playwright(self):
        router = _build_router([
            _make_account(
                id=1, access_layer="playwright", priority=1,
                models_available=["kling_3.0"], daily_limit=10,
            ),
            _make_account(
                id=2, access_layer="api", priority=1,
                models_available=["kling_3.0"], credit_balance=100,
            ),
        ])
        candidates = router.select_candidates(
            _make_request(), budget_mode=BudgetMode.STANDARD
        )
        if len(candidates) >= 2:
            assert candidates[0].account["access_layer"] == "api"

    def test_budget_mode_free_excludes_api(self):
        router = _build_router([
            _make_account(id=1, access_layer="api", models_available=["kling_3.0"]),
            _make_account(
                id=2, access_layer="playwright",
                models_available=["kling_3.0"], daily_limit=10,
            ),
        ])
        candidates = router.select_candidates(
            _make_request(), budget_mode=BudgetMode.FREE
        )
        for c in candidates:
            assert c.account["access_layer"] != "api"

    def test_multiple_models_picks_first_capable(self):
        router = _build_router([
            _make_account(
                id=1,
                models_available=["wan_2.6", "kling_3.0"],
                credit_balance=100.0,
            ),
        ])
        candidates = router.select_candidates(_make_request())
        assert len(candidates) >= 1
        # Should pick one of the capable models
        assert candidates[0].model in ("wan_2.6", "kling_3.0")

    def test_estimated_cost_set(self):
        router = _build_router([
            _make_account(id=1, models_available=["wan_2.6"], credit_balance=100),
        ])
        candidates = router.select_candidates(_make_request())
        assert len(candidates) >= 1
        assert candidates[0].estimated_cost >= 0

    def test_provider_allowlist_filters_to_flow_accounts(self):
        router = _build_router([
            _make_account(
                id=1,
                provider="flow",
                aggregator=None,
                access_layer="playwright",
                models_available=["veo_3.1"],
                daily_limit=100,
                credit_unit="credits",
            ),
            _make_account(
                id=2,
                provider="sora",
                aggregator=None,
                access_layer="playwright",
                models_available=["veo_3.1"],
                daily_limit=100,
                credit_unit="credits",
            ),
        ])
        request = _make_request(duration=8, extra={"provider_allowlist": ["flow"]})

        candidates = router.select_candidates(request)

        assert len(candidates) == 1
        assert candidates[0].account["provider"] == "flow"

    def test_flow_model_alias_with_underscores_matches_registry_model(self):
        router = _build_router([
            _make_account(
                id=3,
                provider="flow",
                aggregator=None,
                access_layer="playwright",
                models_available=["veo_3_1"],
                quality_tier="tier1",
                credit_balance=100,
                credit_unit="credits",
                credentials='{"cdp_url":"http://127.0.0.1:9446"}',
            ),
        ])
        request = _make_request(duration=8, extra={"provider_allowlist": ["flow"]})

        candidates = router.select_candidates(request)

        assert len(candidates) == 1
        assert candidates[0].model == "veo_3.1"


# ---------------------------------------------------------------------------
# Test: generate with fallback
# ---------------------------------------------------------------------------

class TestGenerate:
    @pytest.mark.asyncio
    async def test_successful_generation(self):
        router = _build_router([
            _make_account(id=1, models_available=["wan_2.6"], credit_balance=100),
        ])
        request = _make_request()

        # Mock the adapter's generate method
        mock_result = GenerationResult(
            job_id="job-1", status="completed", video_url="https://example.com/video.mp4"
        )
        adapter = router.pool.get_adapter("1")
        adapter.generate = AsyncMock(return_value=mock_result)

        result = await router.generate(request)
        assert result.status == "completed"
        assert result.job_id == "job-1"

    @pytest.mark.asyncio
    async def test_no_candidates_returns_failed(self):
        router = _build_router([])  # no accounts
        result = await router.generate(_make_request())
        assert result.status == "failed"
        assert "No available accounts" in result.error

    @pytest.mark.asyncio
    async def test_fallback_on_failure(self):
        router = _build_router([
            _make_account(id=1, models_available=["wan_2.6"], credit_balance=100, priority=1),
            _make_account(id=2, models_available=["wan_2.6"], credit_balance=100, priority=2),
        ])
        request = _make_request()

        # First adapter fails, second succeeds
        adapter1 = router.pool.get_adapter("1")
        adapter2 = router.pool.get_adapter("2")
        adapter1.generate = AsyncMock(side_effect=Exception("API error"))
        adapter2.generate = AsyncMock(
            return_value=GenerationResult(job_id="job-2", status="completed")
        )

        result = await router.generate(request)
        assert result.status == "completed"
        assert result.job_id == "job-2"

    @pytest.mark.asyncio
    async def test_all_attempts_fail(self):
        router = _build_router([
            _make_account(id=1, models_available=["wan_2.6"], credit_balance=100),
        ])
        request = _make_request()

        adapter = router.pool.get_adapter("1")
        adapter.generate = AsyncMock(side_effect=Exception("Boom"))

        result = await router.generate(request, max_retries=1)
        assert result.status == "failed"
        assert "All 1 attempts failed" in result.error

    @pytest.mark.asyncio
    async def test_max_retries_limits_attempts(self):
        accounts = [
            _make_account(id=i, models_available=["wan_2.6"], credit_balance=100, priority=i)
            for i in range(1, 6)
        ]
        router = _build_router(accounts)
        request = _make_request()

        # Make all adapters fail
        for i in range(1, 6):
            adapter = router.pool.get_adapter(str(i))
            adapter.generate = AsyncMock(side_effect=Exception("fail"))

        result = await router.generate(request, max_retries=2)
        assert result.status == "failed"
        # Only 2 adapters should have been called
        total_calls = sum(
            router.pool.get_adapter(str(i)).generate.call_count
            for i in range(1, 6)
        )
        assert total_calls == 2

    @pytest.mark.asyncio
    async def test_failed_account_gets_rate_limited(self):
        router = _build_router([
            _make_account(id=1, models_available=["wan_2.6"], credit_balance=100),
            _make_account(id=2, models_available=["wan_2.6"], credit_balance=100),
        ])
        request = _make_request()

        adapter1 = router.pool.get_adapter("1")
        adapter1.generate = AsyncMock(side_effect=Exception("fail"))
        adapter2 = router.pool.get_adapter("2")
        adapter2.generate = AsyncMock(
            return_value=GenerationResult(job_id="ok", status="completed")
        )

        await router.generate(request)
        # Account 1 should be rate-limited after failure
        assert not router.pool.is_available("1")

    @pytest.mark.asyncio
    async def test_fallback_when_first_provider_returns_failed_result(self):
        router = _build_router([
            _make_account(
                id=1,
                provider="flow",
                aggregator=None,
                access_layer="playwright",
                models_available=["veo_3.1"],
                priority=1,
                daily_limit=100,
                credit_unit="credits",
                credentials='{"cdp_url":"http://127.0.0.1:9444"}',
            ),
            _make_account(
                id=2,
                provider="flow",
                aggregator=None,
                access_layer="playwright",
                models_available=["veo_3.1"],
                priority=2,
                daily_limit=100,
                credit_unit="credits",
                credentials='{"cdp_url":"http://127.0.0.1:9445"}',
            ),
        ])
        request = _make_request(duration=8, extra={"provider_allowlist": ["flow"]})

        adapter1 = router.pool.get_adapter("1")
        adapter2 = router.pool.get_adapter("2")
        adapter1.generate = AsyncMock(
            return_value=GenerationResult(
                job_id="",
                status="failed",
                error="Insufficient AI credits for Flow generation: 0 available, 20 required",
            )
        )
        adapter2.generate = AsyncMock(
            return_value=GenerationResult(job_id="job-2", status="processing")
        )

        result = await router.generate(request, max_retries=2)

        assert result.status == "processing"
        assert result.job_id == "job-2"
        assert adapter1.generate.await_count == 1
        assert adapter2.generate.await_count == 1


# ---------------------------------------------------------------------------
# Test: convenience methods
# ---------------------------------------------------------------------------

class TestCreditSnapshot:
    def test_get_credit_snapshot(self):
        router = _build_router([
            _make_account(id=1, access_layer="api", account_name="fal Main"),
        ])
        snapshot = router.get_credit_snapshot()
        assert "fal Main" in snapshot
        assert "Credit Snapshot" in snapshot

    def test_get_credit_snapshot_with_budget(self):
        router = _build_router([])
        snapshot = router.get_credit_snapshot(
            daily_budget={"total": 50.0, "spent": 10.0, "remaining": 40.0}
        )
        assert "Daily Budget" in snapshot


class TestCheckAllCredits:
    @pytest.mark.asyncio
    async def test_check_all_credits(self):
        router = _build_router([
            _make_account(id=1, models_available=["wan_2.6"], credit_balance=100),
        ])
        adapter = router.pool.get_adapter("1")
        adapter.check_credits = AsyncMock(
            return_value=CreditInfo(balance=50.0, unit="usd")
        )

        results = await router.check_all_credits()
        assert "1" in results
        assert results["1"]["balance"] == 50.0

    @pytest.mark.asyncio
    async def test_check_credits_handles_error(self):
        router = _build_router([
            _make_account(id=1, models_available=["wan_2.6"], credit_balance=100),
        ])
        adapter = router.pool.get_adapter("1")
        adapter.check_credits = AsyncMock(side_effect=Exception("Timeout"))

        results = await router.check_all_credits()
        assert results["1"]["status"] == "error"


# ---------------------------------------------------------------------------
# Test: RouteCandidate
# ---------------------------------------------------------------------------

class TestRouteCandidate:
    def test_dataclass_defaults(self):
        acc = _make_account()
        adapter = MagicMock(spec=BaseAdapter)
        c = RouteCandidate(account=acc, adapter=adapter, model="wan_2.6")
        assert c.estimated_cost == 0.0
        assert c.model == "wan_2.6"
