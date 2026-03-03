import pytest
from httpx import ASGITransport, AsyncClient

from apps.api.src.main import app


@pytest.mark.asyncio
async def test_create_job():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/jobs",
            json={
                "type": "clip",
                "source_url": "https://example.com/video.mp4",
                "output_path": "/output/clip_001.mp4",
                "metadata": {"resolution": "1080p"},
            },
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["type"] == "clip"
        assert data["status"] == "pending"
        assert data["source_url"] == "https://example.com/video.mp4"
        assert data["output_path"] == "/output/clip_001.mp4"
        assert data["metadata"] == {"resolution": "1080p"}


@pytest.mark.asyncio
async def test_create_job_metadata_key_not_underscore():
    """API must expose 'metadata' not 'metadata_'."""
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/jobs",
            json={"type": "generate", "metadata": {"key": "val"}},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert "metadata" in data
        assert "metadata_" not in data


@pytest.mark.asyncio
async def test_list_jobs():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        for job_type in ["clip", "generate"]:
            await client.post("/api/v1/jobs", json={"type": job_type})

        resp = await client.get("/api/v1/jobs")
        assert resp.status_code == 200
        assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_get_job():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/jobs", json={"type": "publish"}
        )
        job_id = create_resp.json()["id"]

        resp = await client.get(f"/api/v1/jobs/{job_id}")
        assert resp.status_code == 200
        assert resp.json()["type"] == "publish"


@pytest.mark.asyncio
async def test_get_job_not_found():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/v1/jobs/9999")
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_update_job():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/jobs", json={"type": "analyze"}
        )
        job_id = create_resp.json()["id"]

        resp = await client.patch(
            f"/api/v1/jobs/{job_id}",
            json={"status": "completed", "metadata": {"result": "done"}},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "completed"
        assert resp.json()["metadata"] == {"result": "done"}


@pytest.mark.asyncio
async def test_update_job_error_message():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/jobs", json={"type": "clip"}
        )
        job_id = create_resp.json()["id"]

        resp = await client.patch(
            f"/api/v1/jobs/{job_id}",
            json={"status": "failed", "error_message": "timeout"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "failed"
        assert resp.json()["error_message"] == "timeout"


@pytest.mark.asyncio
async def test_delete_job():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        create_resp = await client.post(
            "/api/v1/jobs", json={"type": "generate"}
        )
        job_id = create_resp.json()["id"]

        resp = await client.delete(f"/api/v1/jobs/{job_id}")
        assert resp.status_code == 204

        resp = await client.get(f"/api/v1/jobs/{job_id}")
        assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_job_invalid_type():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.post(
            "/api/v1/jobs", json={"type": "invalid_type"}
        )
        assert resp.status_code == 422
