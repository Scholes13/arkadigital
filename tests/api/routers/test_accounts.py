import pytest
from httpx import ASGITransport, AsyncClient

from apps.api.src.main import app


@pytest.mark.asyncio
async def test_create_account():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/accounts",
            json={
                "platform": "tiktok",
                "username": "@test_user",
                "credentials": "password123",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["platform"] == "tiktok"
        assert data["username"] == "@test_user"
        assert data["status"] == "active"
        assert "credentials" not in data
        assert "credentials_encrypted" not in data


@pytest.mark.asyncio
async def test_list_accounts():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        for username in ["@user1", "@user2"]:
            await client.post(
                "/api/v1/accounts",
                json={
                    "platform": "youtube",
                    "username": username,
                    "credentials": "secret",
                },
            )

        resp = await client.get("/api/v1/accounts")
        assert resp.status_code == 200
        assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_get_account():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/accounts",
            json={
                "platform": "instagram",
                "username": "@insta_user",
                "credentials": "secret",
            },
        )
        account_id = create_resp.json()["id"]

        resp = await client.get(f"/api/v1/accounts/{account_id}")
        assert resp.status_code == 200
        assert resp.json()["username"] == "@insta_user"


@pytest.mark.asyncio
async def test_get_account_not_found():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/accounts/9999")
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_update_account():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/accounts",
            json={
                "platform": "tiktok",
                "username": "@old_name",
                "credentials": "secret",
            },
        )
        account_id = create_resp.json()["id"]

        resp = await client.patch(
            f"/api/v1/accounts/{account_id}",
            json={"username": "@new_name", "status": "inactive"},
        )
        assert resp.status_code == 200
        assert resp.json()["username"] == "@new_name"
        assert resp.json()["status"] == "inactive"


@pytest.mark.asyncio
async def test_delete_account():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/accounts",
            json={
                "platform": "facebook",
                "username": "@delete_me",
                "credentials": "secret",
            },
        )
        account_id = create_resp.json()["id"]

        resp = await client.delete(f"/api/v1/accounts/{account_id}")
        assert resp.status_code == 204

        resp = await client.get(f"/api/v1/accounts/{account_id}")
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_account_invalid_platform():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/accounts",
            json={
                "platform": "myspace",
                "username": "@nope",
                "credentials": "secret",
            },
        )
        assert resp.status_code == 422
