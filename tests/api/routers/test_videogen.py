import pytest
from httpx import ASGITransport, AsyncClient

from apps.api.src.main import app
from apps.api.src.models.videogen_account import VideoGenAccount

from .conftest import TestSessionLocal


@pytest.mark.asyncio
async def test_create_videogen_account():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/videogen/accounts",
            json={
                "provider": "flow",
                "access_layer": "playwright",
                "account_type": "playwright_paid",
                "account_name": "Browser Profile 1",
                "credentials": '{"cdp_url":"http://127.0.0.1:9444","profile_name":"Browser Profile 1","profile_slug":"browser-profile-1","browser_port":9444}',
                "models_available": ["veo_3.1"],
                "quality_tier": "standard",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["provider"] == "flow"
        assert data["aggregator"] is None
        assert data["account_name"] == "Browser Profile 1"
        assert data["quality_tier"] == "standard"
        assert data["models_available"] == ["veo_3.1"]
        assert "credentials" not in data
        assert "credentials_encrypted" not in data


@pytest.mark.asyncio
async def test_create_flow_videogen_account():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/videogen/accounts",
            json={
                "provider": "flow",
                "access_layer": "playwright",
                "account_type": "playwright_paid",
                "account_name": "Browser Profile 1",
                "credentials": '{"cdp_url":"http://127.0.0.1:9444","profile_name":"Browser Profile 1","profile_slug":"browser-profile-1","browser_port":9444}',
                "models_available": ["veo_3.1"],
                "quality_tier": "standard",
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["provider"] == "flow"
        assert data["access_layer"] == "playwright"
        assert data["models_available"] == ["veo_3.1"]


@pytest.mark.asyncio
async def test_create_flow_videogen_account_with_runtime_metadata_credentials():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/videogen/accounts",
            json={
                "provider": "flow",
                "access_layer": "playwright",
                "account_type": "playwright_paid",
                "account_name": "Browser Profile 2",
                "credentials": '{"cdp_url":"http://127.0.0.1:9445","profile_name":"Browser Profile 2","profile_slug":"browser-profile-2","browser_port":9445}',
                "models_available": ["veo_3.1"],
                "quality_tier": "standard",
                "priority": 2,
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["provider"] == "flow"
        assert data["account_name"] == "Browser Profile 2"
        assert data["priority"] == 2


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
                    "provider": "flow",
                    "access_layer": "playwright",
                    "account_type": "playwright_paid",
                    "account_name": name,
                    "credentials": '{"cdp_url":"http://127.0.0.1:9444"}',
                },
            )

        resp = await client.get("/api/v1/videogen/accounts")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 2
        names = {a["account_name"] for a in data}
        assert names == {"Account A", "Account B"}


@pytest.mark.asyncio
async def test_list_videogen_accounts_excludes_legacy_non_flow_rows():
    async with TestSessionLocal() as db:
        db.add(
            VideoGenAccount(
                provider="sora",
                access_layer="playwright",
                account_type="playwright_paid",
                account_name="Legacy Sora",
                credentials_encrypted="stub",
            )
        )
        await db.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await client.post(
            "/api/v1/videogen/accounts",
            json={
                "provider": "flow",
                "access_layer": "playwright",
                "account_type": "playwright_paid",
                "account_name": "Flow Runtime",
                "credentials": '{"cdp_url":"http://127.0.0.1:9444"}',
            },
        )

        resp = await client.get("/api/v1/videogen/accounts")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 1
        assert data[0]["provider"] == "flow"
        assert data[0]["account_name"] == "Flow Runtime"


@pytest.mark.asyncio
async def test_get_videogen_account():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/videogen/accounts",
            json={
                "provider": "flow",
                "access_layer": "playwright",
                "account_type": "playwright_paid",
                "account_name": "Browser Profile 1",
                "credentials": '{"cdp_url":"http://127.0.0.1:9444"}',
            },
        )
        account_id = create_resp.json()["id"]

        resp = await client.get(f"/api/v1/videogen/accounts/{account_id}")
        assert resp.status_code == 200
        assert resp.json()["account_name"] == "Browser Profile 1"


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
                "provider": "flow",
                "access_layer": "playwright",
                "account_type": "playwright_paid",
                "account_name": "Original Name",
                "credentials": '{"cdp_url":"http://127.0.0.1:9444"}',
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
                "provider": "flow",
                "access_layer": "playwright",
                "account_type": "playwright_paid",
                "account_name": "Delete Me",
                "credentials": '{"cdp_url":"http://127.0.0.1:9444"}',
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
                "provider": "flow",
                "access_layer": "playwright",
                "account_type": "playwright_paid",
                "account_name": "Credit Check",
                "credentials": '{"cdp_url":"http://127.0.0.1:9444"}',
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


@pytest.mark.asyncio
async def test_create_videogen_account_rejects_non_playwright_flow_account():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/videogen/accounts",
            json={
                "provider": "flow",
                "access_layer": "api",
                "account_type": "api_key",
                "account_name": "Bad Flow Runtime",
                "credentials": "key-bad",
            },
        )
        assert resp.status_code == 422
