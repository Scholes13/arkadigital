import pytest

from apps.api.src.schemas.videogen import VideoGenAccountCreate


def test_videogen_account_schema_validates():
    account = VideoGenAccountCreate(
        provider="flow",
        access_layer="playwright",
        account_type="playwright_paid",
        account_name="Browser Profile 1",
        credentials='{"cdp_url":"http://127.0.0.1:9444"}',
        models_available=["veo_3.1"],
    )
    assert account.provider == "flow"
    assert account.quality_tier.value == "standard"


def test_videogen_account_rejects_invalid_provider():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        VideoGenAccountCreate(
            provider="invalid_provider",
            access_layer="api",
            account_type="api_key",
            account_name="Bad",
            credentials="x",
        )


def test_videogen_account_rejects_non_flow_provider():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        VideoGenAccountCreate(
            provider="sora",
            access_layer="playwright",
            account_type="playwright_paid",
            account_name="Legacy Provider",
            credentials="x",
        )


def test_videogen_account_rejects_non_playwright_layer():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        VideoGenAccountCreate(
            provider="flow",
            access_layer="api",
            account_type="api_key",
            account_name="Wrong Layer",
            credentials="x",
        )


def test_account_schema_validates():
    from apps.api.src.schemas.account import AccountCreate

    account = AccountCreate(
        platform="tiktok",
        username="@test_account",
        credentials="password123",
    )
    assert account.platform.value == "tiktok"


def test_niche_schema_validates():
    from apps.api.src.schemas.niche import NicheCreate

    niche = NicheCreate(name="gaming", keywords=["esports", "fps"])
    assert niche.name == "gaming"
    assert len(niche.keywords) == 2


def test_job_schema_validates():
    from apps.api.src.schemas.job import JobCreate

    job = JobCreate(type="clip", source_url="https://example.com/video.mp4")
    assert job.type.value == "clip"
    assert job.metadata == {}


def test_job_rejects_invalid_type():
    from pydantic import ValidationError

    from apps.api.src.schemas.job import JobCreate

    with pytest.raises(ValidationError):
        JobCreate(type="invalid_type")


def test_videogen_update_allows_partial():
    from apps.api.src.schemas.videogen import VideoGenAccountUpdate

    update = VideoGenAccountUpdate(priority=5)
    assert update.priority == 5
    assert update.account_name is None
    assert update.credentials is None


def test_account_update_allows_partial():
    from apps.api.src.schemas.account import AccountUpdate

    update = AccountUpdate(status="inactive")
    assert update.status == "inactive"
    assert update.username is None


def test_niche_update_allows_partial():
    from apps.api.src.schemas.niche import NicheUpdate

    update = NicheUpdate(keywords=["new_keyword"])
    assert update.keywords == ["new_keyword"]
    assert update.name is None


def test_credit_snapshot_schema():
    from apps.api.src.schemas.videogen import CreditSnapshot

    snapshot = CreditSnapshot(
        api_accounts=[{"name": "test", "balance": 100.0}],
        oauth_accounts=[],
        free_accounts=[],
        total_api_balance=100.0,
        daily_budget_total=50.0,
        daily_budget_spent=10.0,
        daily_budget_remaining=40.0,
    )
    assert snapshot.total_api_balance == 100.0
    assert snapshot.daily_budget_remaining == 40.0


def test_analytics_response_schemas():
    from datetime import date, datetime

    from apps.api.src.schemas.analytics import (
        NichePlaybookResponse,
        PostMetricResponse,
        TrendingResponse,
    )

    post = PostMetricResponse(
        id=1,
        post_id="abc123",
        platform="tiktok",
        account_id=1,
        views=1000,
        likes=50,
        comments=10,
        shares=5,
        caption="Test caption",
        hashtags=["#test"],
        posted_at=datetime(2025, 1, 1),
        tracked_date=date(2025, 1, 1),
        created_at=datetime(2025, 1, 1),
    )
    assert post.views == 1000

    playbook = NichePlaybookResponse(
        id=1,
        niche_id=1,
        platform="tiktok",
        top_hashtags=["#gaming"],
        best_times=["18:00"],
        caption_patterns=["pattern1"],
        content_scores={"score": 0.9},
        updated_at=datetime(2025, 1, 1),
    )
    assert playbook.top_hashtags == ["#gaming"]

    trending = TrendingResponse(
        id=1,
        platform="tiktok",
        niche_id=1,
        hashtag="#viral",
        velocity_score=95.5,
        detected_at=datetime(2025, 1, 1),
    )
    assert trending.velocity_score == 95.5
