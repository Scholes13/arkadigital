import datetime as dt

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert

from apps.api.src.main import app
from apps.api.src.models.account import Account
from apps.api.src.models.niche import Niche
from apps.api.src.models.niche_playbook import NichePlaybook
from apps.api.src.models.post_metric import PostMetric
from apps.api.src.models.trending import Trending

from .conftest import TestSessionLocal


async def _seed_account(session) -> int:
    """Create a minimal account and return its id."""
    result = await session.execute(
        insert(Account).values(
            platform="tiktok",
            username="@analytics_user",
            credentials_encrypted="encrypted_secret",
        )
    )
    await session.commit()
    return result.inserted_primary_key[0]


async def _seed_niche(session) -> int:
    """Create a minimal niche and return its id."""
    result = await session.execute(
        insert(Niche).values(name="analytics_niche")
    )
    await session.commit()
    return result.inserted_primary_key[0]


# --- Post Metrics ---


@pytest.mark.asyncio
async def test_list_post_metrics_empty():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/analytics/metrics")
        assert resp.status_code == 200
        assert resp.json() == []


@pytest.mark.asyncio
async def test_list_post_metrics_with_data():
    async with TestSessionLocal() as session:
        account_id = await _seed_account(session)
        await session.execute(
            insert(PostMetric).values(
                post_id="post_001",
                platform="tiktok",
                account_id=account_id,
                views=1000,
                likes=50,
                comments=10,
                shares=5,
                tracked_date=dt.date(2025, 1, 15),
            )
        )
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/analytics/metrics")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["post_id"] == "post_001"
        assert data[0]["views"] == 1000


@pytest.mark.asyncio
async def test_list_post_metrics_filter_by_account():
    async with TestSessionLocal() as session:
        account_id = await _seed_account(session)
        await session.execute(
            insert(PostMetric).values(
                post_id="post_002",
                platform="youtube",
                account_id=account_id,
                tracked_date=dt.date(2025, 2, 1),
            )
        )
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            f"/api/v1/analytics/metrics?account_id={account_id}"
        )
        assert resp.status_code == 200
        assert len(resp.json()) == 1

        resp = await client.get("/api/v1/analytics/metrics?account_id=9999")
        assert resp.status_code == 200
        assert len(resp.json()) == 0


@pytest.mark.asyncio
async def test_get_post_metric():
    async with TestSessionLocal() as session:
        account_id = await _seed_account(session)
        result = await session.execute(
            insert(PostMetric).values(
                post_id="post_003",
                platform="instagram",
                account_id=account_id,
                views=500,
                likes=25,
                comments=3,
                shares=1,
                tracked_date=dt.date(2025, 3, 1),
            )
        )
        await session.commit()
        metric_id = result.inserted_primary_key[0]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(f"/api/v1/analytics/metrics/{metric_id}")
        assert resp.status_code == 200
        assert resp.json()["post_id"] == "post_003"
        assert resp.json()["views"] == 500


@pytest.mark.asyncio
async def test_get_post_metric_not_found():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/analytics/metrics/9999")
        assert resp.status_code == 404


# --- Niche Playbooks ---


@pytest.mark.asyncio
async def test_list_playbooks_empty():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/analytics/playbooks")
        assert resp.status_code == 200
        assert resp.json() == []


@pytest.mark.asyncio
async def test_list_playbooks_with_data():
    async with TestSessionLocal() as session:
        niche_id = await _seed_niche(session)
        await session.execute(
            insert(NichePlaybook).values(
                niche_id=niche_id,
                platform="tiktok",
                top_hashtags=["#viral", "#fyp"],
                best_times=["09:00", "18:00"],
            )
        )
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/analytics/playbooks")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["platform"] == "tiktok"
        assert data[0]["top_hashtags"] == ["#viral", "#fyp"]


@pytest.mark.asyncio
async def test_list_playbooks_filter_by_niche():
    async with TestSessionLocal() as session:
        niche_id = await _seed_niche(session)
        await session.execute(
            insert(NichePlaybook).values(
                niche_id=niche_id, platform="youtube"
            )
        )
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            f"/api/v1/analytics/playbooks?niche_id={niche_id}"
        )
        assert resp.status_code == 200
        assert len(resp.json()) == 1

        resp = await client.get("/api/v1/analytics/playbooks?niche_id=9999")
        assert resp.status_code == 200
        assert len(resp.json()) == 0


@pytest.mark.asyncio
async def test_get_playbook():
    async with TestSessionLocal() as session:
        niche_id = await _seed_niche(session)
        result = await session.execute(
            insert(NichePlaybook).values(
                niche_id=niche_id,
                platform="instagram",
                caption_patterns=["Ask a question", "CTA at end"],
            )
        )
        await session.commit()
        playbook_id = result.inserted_primary_key[0]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            f"/api/v1/analytics/playbooks/{playbook_id}"
        )
        assert resp.status_code == 200
        assert resp.json()["platform"] == "instagram"


@pytest.mark.asyncio
async def test_get_playbook_not_found():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/analytics/playbooks/9999")
        assert resp.status_code == 404


# --- Trending ---


@pytest.mark.asyncio
async def test_list_trending_empty():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/analytics/trending")
        assert resp.status_code == 200
        assert resp.json() == []


@pytest.mark.asyncio
async def test_list_trending_with_data():
    async with TestSessionLocal() as session:
        await session.execute(
            insert(Trending).values(
                platform="tiktok",
                hashtag="#dance",
                velocity_score=95.5,
            )
        )
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/analytics/trending")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["hashtag"] == "#dance"
        assert data[0]["velocity_score"] == 95.5


@pytest.mark.asyncio
async def test_list_trending_filter_by_platform():
    async with TestSessionLocal() as session:
        await session.execute(
            insert(Trending).values(
                platform="tiktok",
                hashtag="#tiktoktrend",
                velocity_score=80.0,
            )
        )
        await session.execute(
            insert(Trending).values(
                platform="youtube",
                hashtag="#youtubetrend",
                velocity_score=70.0,
            )
        )
        await session.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            "/api/v1/analytics/trending?platform=tiktok"
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["hashtag"] == "#tiktoktrend"


@pytest.mark.asyncio
async def test_get_trending():
    async with TestSessionLocal() as session:
        result = await session.execute(
            insert(Trending).values(
                platform="instagram",
                hashtag="#reels",
                velocity_score=60.0,
            )
        )
        await session.commit()
        trending_id = result.inserted_primary_key[0]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get(
            f"/api/v1/analytics/trending/{trending_id}"
        )
        assert resp.status_code == 200
        assert resp.json()["hashtag"] == "#reels"


@pytest.mark.asyncio
async def test_get_trending_not_found():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/analytics/trending/9999")
        assert resp.status_code == 404
