from __future__ import annotations

from datetime import datetime, timedelta, timezone

from core.agent.restoration_timelapse_scorer import RestorationSubnicheScorer


def test_restoration_scorer_weights_account_history_more_than_market_trends():
    scorer = RestorationSubnicheScorer()

    ranked = scorer.rank_subniches(
        historical_scores={
            "restorasi:restorasi-mobil": 0.90,
            "restorasi:renovasi-rumah": 0.40,
        },
        market_trend_scores={
            "restorasi:restorasi-mobil": 0.10,
            "restorasi:renovasi-rumah": 1.00,
        },
        last_tested_at={},
        now=datetime(2026, 4, 2, tzinfo=timezone.utc),
    )

    assert ranked[0].subniche == "restorasi:restorasi-mobil"
    assert ranked[0].total_score > ranked[1].total_score


def test_dormant_subniche_resurfaces_after_freshness_window():
    scorer = RestorationSubnicheScorer(freshness_window_days=7, dormant_after_days=21)
    now = datetime(2026, 4, 2, tzinfo=timezone.utc)

    ranked = scorer.rank_subniches(
        historical_scores={
            "restorasi:restorasi-mobil": 0.8,
            "restorasi:restorasi-objek-kecil": 0.1,
        },
        market_trend_scores={
            "restorasi:restorasi-mobil": 0.4,
            "restorasi:restorasi-objek-kecil": 0.6,
        },
        last_tested_at={
            "restorasi:restorasi-mobil": now - timedelta(days=2),
            "restorasi:restorasi-objek-kecil": now - timedelta(days=30),
        },
        now=now,
    )

    objek = next(item for item in ranked if item.subniche == "restorasi:restorasi-objek-kecil")

    assert objek.status == "dormant"
    assert objek.freshness_bonus > 0
