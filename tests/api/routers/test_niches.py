import pytest
from httpx import ASGITransport, AsyncClient

from apps.api.src.main import app


@pytest.mark.asyncio
async def test_create_niche():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/niches",
            json={
                "name": "fitness",
                "watchlist_channels": ["@fitguru", "@gymbro"],
                "keywords": ["workout", "gains"],
                "posting_schedule": {"mon": "09:00", "wed": "09:00"},
                "settings": {"auto_post": True},
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["name"] == "fitness"
        assert data["watchlist_channels"] == ["@fitguru", "@gymbro"]
        assert data["keywords"] == ["workout", "gains"]
        assert data["posting_schedule"] == {"mon": "09:00", "wed": "09:00"}
        assert data["settings"] == {"auto_post": True}


@pytest.mark.asyncio
async def test_list_niches():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        for name in ["cooking", "gaming"]:
            await client.post("/api/v1/niches", json={"name": name})

        resp = await client.get("/api/v1/niches")
        assert resp.status_code == 200
        assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_get_niche():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/niches", json={"name": "travel"}
        )
        niche_id = create_resp.json()["id"]

        resp = await client.get(f"/api/v1/niches/{niche_id}")
        assert resp.status_code == 200
        assert resp.json()["name"] == "travel"


@pytest.mark.asyncio
async def test_get_niche_not_found():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/niches/9999")
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_update_niche():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/niches", json={"name": "old_name"}
        )
        niche_id = create_resp.json()["id"]

        resp = await client.patch(
            f"/api/v1/niches/{niche_id}",
            json={"name": "new_name", "keywords": ["updated"]},
        )
        assert resp.status_code == 200
        assert resp.json()["name"] == "new_name"
        assert resp.json()["keywords"] == ["updated"]


@pytest.mark.asyncio
async def test_delete_niche():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/niches", json={"name": "delete_me"}
        )
        niche_id = create_resp.json()["id"]

        resp = await client.delete(f"/api/v1/niches/{niche_id}")
        assert resp.status_code == 204

        resp = await client.get(f"/api/v1/niches/{niche_id}")
        assert resp.status_code == 404
