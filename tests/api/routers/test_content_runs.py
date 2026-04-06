import pytest
from httpx import ASGITransport, AsyncClient

from apps.api.src.main import app


@pytest.mark.asyncio
async def test_create_content_run_enqueues_planning(monkeypatch):
    queued: dict[str, int] = {}

    def fake_enqueue(run_id: int):
        queued["run_id"] = run_id

    monkeypatch.setattr(
        "apps.api.src.routers.content_runs.enqueue_plan_content_run",
        fake_enqueue,
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/api/v1/content-runs",
            json={
                "lane": "generated_short_youtube",
                "topic_input": "Roman empire fact short",
            },
        )

    assert response.status_code == 201
    payload = response.json()
    assert payload["lane"] == "generated_short_youtube"
    assert payload["status"] == "planned"
    assert payload["current_stage"] == "planned"
    assert queued["run_id"] == payload["id"]


@pytest.mark.asyncio
async def test_list_content_runs():
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        for topic in ["Roman empire fact short", "Ottoman empire fact short"]:
            await client.post(
                "/api/v1/content-runs",
                json={
                    "lane": "generated_short_youtube",
                    "topic_input": topic,
                },
            )

        response = await client.get("/api/v1/content-runs")

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 2
    assert payload[0]["topic_input"] == "Roman empire fact short"


@pytest.mark.asyncio
async def test_get_content_run():
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        create_response = await client.post(
            "/api/v1/content-runs",
            json={
                "lane": "generated_short_youtube",
                "topic_input": "Roman empire fact short",
            },
        )
        run_id = create_response.json()["id"]

        response = await client.get(f"/api/v1/content-runs/{run_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == run_id
    assert payload["topic_input"] == "Roman empire fact short"


@pytest.mark.asyncio
async def test_create_content_run_rejects_unknown_account_id():
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.post(
            "/api/v1/content-runs",
            json={
                "lane": "generated_short_youtube",
                "topic_input": "Roman empire fact short",
                "account_id": 999,
            },
        )

    assert response.status_code == 404
    assert response.json()["detail"] == "Publish account not found"
