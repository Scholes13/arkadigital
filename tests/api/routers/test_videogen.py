import pytest
from httpx import ASGITransport, AsyncClient

from apps.api.src.main import app


@pytest.mark.asyncio
async def test_create_videogen_account():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/videogen/accounts",
            json={
                "provider": "kling",
                "aggregator": "fal",
                "access_layer": "api",
                "account_type": "api_key",
                "account_name": "fal.ai Main",
                "credentials": "fal-test-key",
                "models_available": ["kling_3.0", "sora_2", "wan_2.6"],
                "quality_tier": "premium",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["provider"] == "kling"
        assert data["aggregator"] == "fal"
        assert data["account_name"] == "fal.ai Main"
        assert data["quality_tier"] == "premium"
        assert data["models_available"] == ["kling_3.0", "sora_2", "wan_2.6"]
        assert "credentials" not in data
        assert "credentials_encrypted" not in data


@pytest.mark.asyncio
async def test_list_videogen_accounts():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # Create two accounts
        for name in ["Account A", "Account B"]:
            await client.post(
                "/api/v1/videogen/accounts",
                json={
                    "provider": "sora",
                    "access_layer": "api",
                    "account_type": "api_key",
                    "account_name": name,
                    "credentials": "key-123",
                },
            )

        resp = await client.get("/api/v1/videogen/accounts")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 2
        names = {a["account_name"] for a in data}
        assert names == {"Account A", "Account B"}


@pytest.mark.asyncio
async def test_get_videogen_account():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/videogen/accounts",
            json={
                "provider": "wan",
                "access_layer": "api",
                "account_type": "api_key",
                "account_name": "Wan Account",
                "credentials": "key-456",
            },
        )
        account_id = create_resp.json()["id"]

        resp = await client.get(f"/api/v1/videogen/accounts/{account_id}")
        assert resp.status_code == 200
        assert resp.json()["account_name"] == "Wan Account"


@pytest.mark.asyncio
async def test_get_videogen_account_not_found():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/videogen/accounts/9999")
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_update_videogen_account():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/videogen/accounts",
            json={
                "provider": "kling",
                "access_layer": "api",
                "account_type": "api_key",
                "account_name": "Original Name",
                "credentials": "key-789",
            },
        )
        account_id = create_resp.json()["id"]

        resp = await client.patch(
            f"/api/v1/videogen/accounts/{account_id}",
            json={"account_name": "Updated Name", "priority": 1},
        )
        assert resp.status_code == 200
        assert resp.json()["account_name"] == "Updated Name"
        assert resp.json()["priority"] == 1


@pytest.mark.asyncio
async def test_delete_videogen_account():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/videogen/accounts",
            json={
                "provider": "pika",
                "access_layer": "api",
                "account_type": "api_key",
                "account_name": "Delete Me",
                "credentials": "key-del",
            },
        )
        account_id = create_resp.json()["id"]

        resp = await client.delete(f"/api/v1/videogen/accounts/{account_id}")
        assert resp.status_code == 204

        resp = await client.get(f"/api/v1/videogen/accounts/{account_id}")
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_videogen_credits():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/videogen/accounts",
            json={
                "provider": "luma",
                "access_layer": "api",
                "account_type": "api_key",
                "account_name": "Credit Check",
                "credentials": "key-cred",
                "daily_limit": 50.0,
                "monthly_limit": 500.0,
            },
        )
        account_id = create_resp.json()["id"]

        resp = await client.get(f"/api/v1/videogen/accounts/{account_id}/credits")
        assert resp.status_code == 200
        data = resp.json()
        assert data["account_id"] == account_id
        assert data["credit_balance"] == 0.0
        assert data["daily_limit"] == 50.0
        assert data["monthly_limit"] == 500.0


@pytest.mark.asyncio
async def test_create_videogen_account_invalid_provider():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/videogen/accounts",
            json={
                "provider": "invalid_provider",
                "access_layer": "api",
                "account_type": "api_key",
                "account_name": "Bad Provider",
                "credentials": "key-bad",
            },
        )
        assert resp.status_code == 422
