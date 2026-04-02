"""Score restoration subniches using account history, market trends, and freshness."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


HISTORICAL_WEIGHT = 0.7
MARKET_TREND_WEIGHT = 0.2
FRESHNESS_WEIGHT = 0.1


@dataclass(frozen=True)
class RestorationSubnicheScore:
    """Combined score result for one restoration subniche."""

    subniche: str
    historical_score: float
    market_trend_score: float
    freshness_bonus: float
    total_score: float
    status: str


class RestorationSubnicheScorer:
    """Rank restoration subniches with history-dominant weighting."""

    def __init__(
        self,
        *,
        historical_weight: float = HISTORICAL_WEIGHT,
        market_trend_weight: float = MARKET_TREND_WEIGHT,
        freshness_weight: float = FRESHNESS_WEIGHT,
        freshness_window_days: int = 7,
        dormant_after_days: int = 21,
    ) -> None:
        self.historical_weight = historical_weight
        self.market_trend_weight = market_trend_weight
        self.freshness_weight = freshness_weight
        self.freshness_window_days = freshness_window_days
        self.dormant_after_days = dormant_after_days

    def rank_subniches(
        self,
        *,
        historical_scores: dict[str, float],
        market_trend_scores: dict[str, float],
        last_tested_at: dict[str, datetime],
        now: datetime | None = None,
    ) -> list[RestorationSubnicheScore]:
        """Return ranked restoration subniches."""
        current_time = now or datetime.now(timezone.utc)
        subniches = sorted(
            set(historical_scores) | set(market_trend_scores) | set(last_tested_at)
        )
        ranked: list[RestorationSubnicheScore] = []

        for subniche in subniches:
            historical_score = float(historical_scores.get(subniche, 0.0))
            market_trend_score = float(market_trend_scores.get(subniche, 0.0))
            freshness_bonus, status = self._freshness_and_status(
                subniche=subniche,
                last_tested_at=last_tested_at.get(subniche),
                now=current_time,
            )
            total_score = (
                historical_score * self.historical_weight
                + market_trend_score * self.market_trend_weight
                + freshness_bonus * self.freshness_weight
            )
            ranked.append(
                RestorationSubnicheScore(
                    subniche=subniche,
                    historical_score=historical_score,
                    market_trend_score=market_trend_score,
                    freshness_bonus=freshness_bonus,
                    total_score=round(total_score, 6),
                    status=status,
                )
            )

        return sorted(ranked, key=lambda item: item.total_score, reverse=True)

    def _freshness_and_status(
        self,
        *,
        subniche: str,
        last_tested_at: datetime | None,
        now: datetime,
    ) -> tuple[float, str]:
        """Compute freshness bonus and active/reduced/dormant state."""
        if last_tested_at is None:
            return 1.0, "active"

        if last_tested_at.tzinfo is None:
            last_tested_at = last_tested_at.replace(tzinfo=timezone.utc)

        days_since_test = max((now - last_tested_at).days, 0)
        if days_since_test >= self.dormant_after_days:
            return 1.0, "dormant"
        if days_since_test >= self.freshness_window_days:
            return min(days_since_test / self.dormant_after_days, 1.0), "reduced"
        return 0.0, "active"
