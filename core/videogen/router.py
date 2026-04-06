"""Smart Video Gen Router — orchestrates the triple-layer multi-account system.

Routing logic:
  1. Filter models capable of the requested task (T2V, I2V, style)
  2. Sort accounts: L1 (API) → L2 (OAuth) → L3 (Playwright); within same
     layer by priority then by credits remaining
  3. Check credit sufficiency for estimated cost
  4. Apply budget mode filter (premium / standard / budget / free)
  5. Execute with auto-fallback on failure to next account in queue
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Sequence

from core.videogen.adapters.base import (
    BaseAdapter,
    BudgetMode,
    GenerationRequest,
    GenerationResult,
)
from core.videogen.account_pool import AccountPool
from core.videogen.credit_manager import CreditManager
from core.videogen.models_registry import ModelsRegistry

logger = logging.getLogger(__name__)


def _normalize_model_name(name: str) -> str:
    return str(name or "").strip().lower().replace(".", "_")


@dataclass
class RouteCandidate:
    """A (account, adapter) pair selected by the router."""
    account: dict[str, Any]
    adapter: BaseAdapter
    model: str
    estimated_cost: float = 0.0


class VideoGenRouter:
    """Smart routing engine for video generation.

    Selects the best account/model combination for a given request,
    with automatic fallback on failure.

    Usage::

        router = VideoGenRouter(pool=account_pool)
        result = await router.generate(request, budget_mode=BudgetMode.STANDARD)
    """

    def __init__(
        self,
        pool: AccountPool | None = None,
        credit_manager: CreditManager | None = None,
        registry: ModelsRegistry | None = None,
    ) -> None:
        self._registry = registry or ModelsRegistry()
        self._credit_mgr = credit_manager or CreditManager(self._registry)
        self._pool = pool or AccountPool()

    @property
    def pool(self) -> AccountPool:
        return self._pool

    @property
    def registry(self) -> ModelsRegistry:
        return self._registry

    @property
    def credit_manager(self) -> CreditManager:
        return self._credit_mgr

    # -- main entry point ----------------------------------------------------

    async def generate(
        self,
        request: GenerationRequest,
        *,
        budget_mode: BudgetMode = BudgetMode.STANDARD,
        max_retries: int = 3,
    ) -> GenerationResult:
        """Route a generation request to the best available account.

        Tries candidates in priority order.  On failure, falls back to
        the next candidate.

        Parameters
        ----------
        request : GenerationRequest
        budget_mode : BudgetMode
        max_retries : int
            Max number of accounts to try before giving up.

        Returns
        -------
        GenerationResult
        """
        candidates = self.select_candidates(
            request, budget_mode=budget_mode
        )

        if not candidates:
            return GenerationResult(
                job_id="",
                status="failed",
                error="No available accounts for this request",
            )

        last_error = ""
        for i, candidate in enumerate(candidates[:max_retries]):
            try:
                logger.info(
                    "Attempt %d/%d: %s via %s (est. $%.4f)",
                    i + 1,
                    min(len(candidates), max_retries),
                    candidate.model,
                    candidate.account.get("account_name"),
                    candidate.estimated_cost,
                )
                result = await candidate.adapter.generate(request)
                if result.status == "failed":
                    last_error = result.error or "Generation failed"
                    acc_id = str(candidate.account.get("id", ""))
                    logger.warning(
                        "Attempt %d returned failed status for %s: %s",
                        i + 1,
                        acc_id,
                        last_error,
                    )
                    if self._is_credit_exhaustion_error(result.error):
                        self._pool.mark_depleted(acc_id)
                    else:
                        self._pool.mark_rate_limited(acc_id, retry_after_seconds=300)
                    continue
                result.raw = {
                    **(result.raw or {}),
                    "account_id": str(candidate.account.get("id", "")),
                    "model": candidate.model,
                }
                return result
            except Exception as e:
                last_error = str(e)
                acc_id = str(candidate.account.get("id", ""))
                logger.warning(
                    "Attempt %d failed for %s: %s", i + 1, acc_id, e
                )
                # Mark as rate-limited for this cycle
                self._pool.mark_rate_limited(acc_id, retry_after_seconds=300)
                continue

        return GenerationResult(
            job_id="",
            status="failed",
            error=f"All {min(len(candidates), max_retries)} attempts failed. Last error: {last_error}",
        )

    @staticmethod
    def _is_credit_exhaustion_error(error: str | None) -> bool:
        normalized = str(error or "").strip().lower()
        if not normalized:
            return False
        return any(
            token in normalized
            for token in (
                "insufficient",
                "not enough credit",
                "not enough credits",
                "credit exhausted",
                "credits exhausted",
                "saldo habis",
                "quota exceeded",
            )
        )

    # -- candidate selection -------------------------------------------------

    def select_candidates(
        self,
        request: GenerationRequest,
        *,
        budget_mode: BudgetMode = BudgetMode.STANDARD,
    ) -> list[RouteCandidate]:
        """Select and rank candidate (account, adapter) pairs.

        Steps:
          1. Get models capable of the requested mode/style
          2. Get active accounts
          3. Filter by budget mode
          4. Match accounts to capable models
          5. Check credit sufficiency
          6. Sort by layer priority → account priority → credits
          7. Instantiate adapters
        """
        mode = request.mode.value
        style = request.style_hint
        duration = request.duration

        # 1. Capable models
        capable_models = self._registry.filter_capable(
            mode, min_duration=duration, style=style
        )
        if not capable_models:
            capable_models = self._registry.filter_by_mode(mode)
        capable_model_names = {m.model_name for m in capable_models}
        capable_model_lookup = {
            _normalize_model_name(model_name): model_name
            for model_name in capable_model_names
        }

        # 2. Active accounts
        active = self._pool.get_active_accounts()

        provider_allowlist = request.extra.get("provider_allowlist", [])
        if provider_allowlist:
            allowed = {
                str(provider).strip().lower()
                for provider in provider_allowlist
                if str(provider).strip()
            }
            active = [
                acc
                for acc in active
                if str(acc.get("provider", "")).strip().lower() in allowed
            ]

        # 3. Budget mode filter
        active = self._credit_mgr.filter_by_budget_mode(active, budget_mode)

        # 4. Match accounts → models, 5. Check credits
        candidates: list[RouteCandidate] = []
        for acc in active:
            available_models = acc.get("models_available", [])
            matched = [
                capable_model_lookup[_normalize_model_name(model_name)]
                for model_name in available_models
                if _normalize_model_name(model_name) in capable_model_lookup
            ]
            if not matched:
                continue

            best_model = matched[0]
            est_cost = self._registry.estimate_cost(best_model, duration) or 0
            if not self._credit_mgr.check_sufficient_credits(acc, est_cost):
                continue

            acc_id = str(acc.get("id", ""))
            adapter = self._pool.get_adapter(acc_id)
            if adapter is None:
                continue

            candidates.append(
                RouteCandidate(
                    account=acc,
                    adapter=adapter,
                    model=best_model,
                    estimated_cost=est_cost,
                )
            )

        # 6. Sort by layer → priority → credits
        sorted_accounts = self._pool.sort_by_priority(
            [c.account for c in candidates]
        )
        # Re-order candidates to match sorted accounts
        acc_id_order = [str(a.get("id")) for a in sorted_accounts]
        candidates.sort(
            key=lambda c: acc_id_order.index(str(c.account.get("id")))
            if str(c.account.get("id")) in acc_id_order
            else 999
        )

        return candidates

    # -- convenience methods -------------------------------------------------

    def get_credit_snapshot(
        self, daily_budget: dict[str, float] | None = None
    ) -> str:
        """Get formatted credit snapshot string for LLM context."""
        accounts = self._pool.get_all_accounts()
        return self._credit_mgr.get_credit_snapshot(
            accounts, daily_budget=daily_budget
        )

    async def check_all_credits(self) -> dict[str, Any]:
        """Poll credit balances for all API accounts."""
        results = {}
        for acc in self._pool.get_all_accounts():
            acc_id = str(acc.get("id", ""))
            adapter = self._pool.get_adapter(acc_id)
            if adapter is None:
                continue
            try:
                info = await adapter.check_credits()
                results[acc_id] = {
                    "balance": info.balance,
                    "unit": info.unit,
                    "status": "ok",
                }
            except Exception as e:
                results[acc_id] = {"status": "error", "error": str(e)}
        return results
