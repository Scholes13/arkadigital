"""Credit Manager — tracks balances, enforces budgets, provides snapshots.

Responsible for:
  - Generating formatted credit snapshots for LLM agent context injection
  - Deducting credits after job completion
  - Refreshing balances via provider APIs
  - Enforcing daily budget limits
  - Estimating costs across all accounts
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Sequence

from core.videogen.adapters.base import BudgetMode
from core.videogen.models_registry import ModelsRegistry

logger = logging.getLogger(__name__)


class CreditManager:
    """Manages credit state across all video-gen accounts.

    Works with in-memory account data passed from ``AccountPool``.
    Does NOT directly query the database — the pool feeds it.
    """

    def __init__(self, registry: ModelsRegistry | None = None) -> None:
        self._registry = registry or ModelsRegistry()

    # -- credit snapshot (for LLM context) -----------------------------------

    def get_credit_snapshot(
        self,
        accounts: Sequence[dict[str, Any]],
        daily_budget: dict[str, float] | None = None,
    ) -> str:
        """Build a human-readable credit snapshot string for LLM context.

        Parameters
        ----------
        accounts : list of dicts
            Each dict has keys: id, provider, access_layer, account_name,
            credit_balance, credit_unit, daily_limit, daily_used,
            monthly_limit, monthly_used, models_available, status.
        daily_budget : dict, optional
            Keys: "total", "spent", "remaining".

        Returns
        -------
        str
            Formatted multi-line credit snapshot.
        """
        api_accounts = [a for a in accounts if a.get("access_layer") == "api"]
        oauth_accounts = [a for a in accounts if a.get("access_layer") == "oauth"]
        free_accounts = [a for a in accounts if a.get("access_layer") == "playwright"]

        lines: list[str] = ["=== Video Gen Credit Snapshot ===", ""]

        # API accounts
        if api_accounts:
            lines.append("API Accounts:")
            total_api = 0.0
            for a in api_accounts:
                bal = a.get("credit_balance", 0)
                unit = a.get("credit_unit", "usd")
                name = a.get("account_name", "?")
                status = a.get("status", "?")
                lines.append(f"  - {name}: {bal:.2f} {unit} [{status}]")
                if unit == "usd":
                    total_api += bal
            lines.append(f"  Total API balance: ${total_api:.2f}")
            lines.append("")

        # OAuth accounts
        if oauth_accounts:
            lines.append("OAuth Subscription Accounts:")
            for a in oauth_accounts:
                name = a.get("account_name", "?")
                monthly_limit = a.get("monthly_limit") or "unlimited"
                monthly_used = a.get("monthly_used", 0)
                status = a.get("status", "?")
                lines.append(
                    f"  - {name}: {monthly_used}/{monthly_limit} used [{status}]"
                )
            lines.append("")

        # Free accounts
        if free_accounts:
            lines.append("Free Tier Accounts (Playwright):")
            for a in free_accounts:
                name = a.get("account_name", "?")
                daily_limit = a.get("daily_limit") or "?"
                daily_used = a.get("daily_used", 0)
                status = a.get("status", "?")
                lines.append(
                    f"  - {name}: {daily_used}/{daily_limit} daily [{status}]"
                )
            lines.append("")

        # Daily budget
        if daily_budget:
            total = daily_budget.get("total", 0)
            spent = daily_budget.get("spent", 0)
            remaining = daily_budget.get("remaining", total - spent)
            lines.append(f"Daily Budget: ${spent:.2f} spent / ${total:.2f} limit")
            lines.append(f"  Remaining: ${remaining:.2f}")
            lines.append("")

        # Cost estimates
        lines.append("Cost estimates (5s video segment):")
        for model_name in ["kling_3.0", "sora_2", "wan_2.6", "hailuo_minimax"]:
            cost = self._registry.estimate_cost(model_name, 5)
            if cost is not None:
                info = self._registry.get(model_name)
                label = info.provider if info else model_name
                lines.append(f"  {label} ({model_name}): ~${cost:.2f}")

        return "\n".join(lines)

    # -- credit operations ---------------------------------------------------

    def deduct_credits(
        self, account: dict[str, Any], cost: float
    ) -> dict[str, Any]:
        """Return a new account dict with credits deducted.

        Does NOT mutate the input dict.
        """
        updated = dict(account)
        updated["credit_balance"] = max(0, account.get("credit_balance", 0) - cost)
        updated["daily_used"] = account.get("daily_used", 0) + cost
        updated["monthly_used"] = account.get("monthly_used", 0) + cost
        return updated

    def check_daily_budget(
        self, daily_budget: dict[str, float], estimated_cost: float
    ) -> bool:
        """Return True if the estimated cost fits within the daily budget."""
        remaining = daily_budget.get("remaining", 0)
        return estimated_cost <= remaining

    def estimate_job_cost(
        self, model_name: str, duration: int, segments: int = 1
    ) -> float | None:
        """Estimate total cost for a job (model × duration × segments)."""
        per_segment = self._registry.estimate_cost(model_name, duration)
        if per_segment is None:
            return None
        return round(per_segment * segments, 4)

    def get_cheapest_option(
        self,
        accounts: Sequence[dict[str, Any]],
        duration: int = 5,
        mode: str = "t2v",
    ) -> dict[str, Any] | None:
        """Find the cheapest active account for a given task.

        Returns the account dict, or None if nothing is available.
        """
        capable = self._registry.filter_by_mode(mode)
        capable_names = {m.model_name for m in capable}

        candidates: list[tuple[float, dict[str, Any]]] = []
        for acc in accounts:
            if acc.get("status") not in ("active",):
                continue
            for model in acc.get("models_available", []):
                if model in capable_names:
                    cost = self._registry.estimate_cost(model, duration) or 999
                    candidates.append((cost, acc))
                    break

        if not candidates:
            return None
        candidates.sort(key=lambda x: x[0])
        return candidates[0][1]

    def filter_by_budget_mode(
        self,
        accounts: Sequence[dict[str, Any]],
        budget_mode: BudgetMode,
    ) -> list[dict[str, Any]]:
        """Filter accounts based on budget mode."""
        def _normalized_tier(account: dict[str, Any]) -> str:
            tier = str(account.get("quality_tier") or "").strip().lower()
            if tier == "tier1":
                return "premium"
            return tier

        if budget_mode == BudgetMode.FREE:
            return [
                a for a in accounts
                if a.get("access_layer") in ("oauth", "playwright")
            ]
        elif budget_mode == BudgetMode.BUDGET:
            return [a for a in accounts if _normalized_tier(a) in ("budget", "standard")]
        elif budget_mode == BudgetMode.STANDARD:
            return [a for a in accounts if _normalized_tier(a) in ("standard", "premium")]
        else:  # PREMIUM
            return [a for a in accounts if _normalized_tier(a) == "premium"]

    def check_sufficient_credits(
        self, account: dict[str, Any], estimated_cost: float
    ) -> bool:
        """Check if an account has enough credits for the estimated cost."""
        layer = account.get("access_layer", "api")
        balance = account.get("credit_balance")

        if isinstance(balance, (int, float)) and estimated_cost > 0:
            return float(balance) >= float(estimated_cost)

        if layer == "playwright":
            # Free tier — check daily limit
            daily_limit = account.get("daily_limit")
            daily_used = account.get("daily_used", 0)
            if daily_limit is not None:
                return daily_used < daily_limit
            return True

        if layer == "oauth":
            # Subscription — check monthly limit
            monthly_limit = account.get("monthly_limit")
            monthly_used = account.get("monthly_used", 0)
            if monthly_limit is not None:
                return monthly_used < monthly_limit
            return True

        # API — check balance
        balance = account.get("credit_balance", 0)
        return float(balance or 0) >= float(estimated_cost)
