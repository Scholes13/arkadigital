from __future__ import annotations

from pathlib import Path

import pytest

from core.videogen.adapters.base import GenerationMode, GenerationRequest


@pytest.mark.asyncio
async def test_flow_adapter_generates_with_cdp_backed_client(monkeypatch):
    from core.videogen.adapters.flow_adapter import FlowAdapter

    calls: dict[str, object] = {}

    class FakeFlowAPIClient:
        def __init__(self, access_token: str, cdp_url: str | None = None):
            calls["client_init"] = {
                "access_token": access_token,
                "cdp_url": cdp_url,
            }

        @staticmethod
        async def get_token_from_cdp(cdp_url: str) -> str:
            calls["token_cdp_url"] = cdp_url
            return "token-from-cdp"

        async def get_credits(self) -> dict:
            calls["get_credits"] = True
            return {"credits": 80}

        async def create_project(self, title: str | None = None) -> str:
            calls["project_title"] = title
            return "project-123"

        async def generate_text_to_video(
            self,
            prompt: str,
            project_id: str,
            aspect_ratio: str = "landscape",
            model: str = "veo3.1",
            seed: int | None = None,
        ) -> dict:
            calls["generate"] = {
                "prompt": prompt,
                "project_id": project_id,
                "aspect_ratio": aspect_ratio,
                "model": model,
                "seed": seed,
            }
            return {
                "operations": [
                    {
                        "operation": {
                            "name": "media-456",
                        }
                    }
                ],
                "remainingCredits": 80,
            }

        async def close(self) -> None:
            calls["closed"] = True

    monkeypatch.setattr("core.videogen.adapters.flow_adapter.FlowAPIClient", FakeFlowAPIClient)

    adapter = FlowAdapter(
        account_id="acct-1",
        credentials={"cdp_url": "http://127.0.0.1:9444"},
    )

    result = await adapter.generate(
        GenerationRequest(
            prompt="Restore a rusty vise with dramatic sparks and before-after reveal.",
            mode=GenerationMode.T2V,
            duration=8,
            aspect_ratio="9:16",
        )
    )

    assert result.status == "processing"
    assert result.job_id == "project-123:media-456"
    assert calls["token_cdp_url"] == "http://127.0.0.1:9444"
    assert calls["client_init"] == {
        "access_token": "token-from-cdp",
        "cdp_url": "http://127.0.0.1:9444",
    }
    assert calls["generate"] == {
        "prompt": "Restore a rusty vise with dramatic sparks and before-after reveal.",
        "project_id": "project-123",
        "aspect_ratio": "9:16",
        "model": "veo3.1",
        "seed": None,
    }
    assert result.raw["project_id"] == "project-123"
    assert result.raw["media_name"] == "media-456"
    assert result.raw["model"] == "veo3.1"
    assert calls["closed"] is True


@pytest.mark.asyncio
async def test_flow_adapter_download_waits_and_moves_video(monkeypatch, tmp_path: Path):
    from core.videogen.adapters.flow_adapter import FlowAdapter

    downloaded = tmp_path / "flow_media-456.mp4"
    downloaded.write_bytes(b"flow-video")
    target = tmp_path / "nested" / "output.mp4"
    calls: dict[str, object] = {}

    class FakeFlowAPIClient:
        def __init__(self, access_token: str, cdp_url: str | None = None):
            calls["client_init"] = {
                "access_token": access_token,
                "cdp_url": cdp_url,
            }

        @staticmethod
        async def get_token_from_cdp(cdp_url: str) -> str:
            calls["token_cdp_url"] = cdp_url
            return "token-from-cdp"

        async def get_credits(self) -> dict:
            calls["get_credits"] = True
            return {"credits": 80}

        async def wait_for_completion(
            self,
            media_name: str,
            project_id: str,
            timeout: int = 300,
            poll_interval: int = 10,
        ) -> dict:
            calls["wait"] = {
                "media_name": media_name,
                "project_id": project_id,
                "timeout": timeout,
                "poll_interval": poll_interval,
            }
            return {"name": media_name}

        async def download_video(
            self,
            media_name: str,
            output_dir: str = "outputs",
            project_id: str | None = None,
        ) -> str | None:
            calls["download"] = {
                "media_name": media_name,
                "output_dir": output_dir,
                "project_id": project_id,
            }
            return str(downloaded)

        async def close(self) -> None:
            calls["closed"] = True

    monkeypatch.setattr("core.videogen.adapters.flow_adapter.FlowAPIClient", FakeFlowAPIClient)

    adapter = FlowAdapter(
        account_id="acct-1",
        credentials={"cdp_url": "http://127.0.0.1:9444"},
    )

    local_path = await adapter.download("project-123:media-456", str(target))

    assert local_path == str(target)
    assert target.read_bytes() == b"flow-video"
    assert calls["wait"]["media_name"] == "media-456"
    assert calls["wait"]["project_id"] == "project-123"
    assert calls["download"]["media_name"] == "media-456"
    assert calls["download"]["project_id"] == "project-123"
    assert calls["closed"] is True


@pytest.mark.asyncio
async def test_flow_adapter_i2v_does_not_pass_unsupported_model_arg(monkeypatch):
    from core.videogen.adapters.flow_adapter import FlowAdapter

    calls: dict[str, object] = {}

    class FakeFlowAPIClient:
        def __init__(self, access_token: str, cdp_url: str | None = None):
            calls["client_init"] = {
                "access_token": access_token,
                "cdp_url": cdp_url,
            }

        @staticmethod
        async def get_token_from_cdp(cdp_url: str) -> str:
            return "token-from-cdp"

        async def get_credits(self) -> dict:
            calls["get_credits"] = True
            return {"credits": 80}

        async def create_project(self, title: str | None = None) -> str:
            return "project-123"

        async def generate_image_to_video(
            self,
            prompt: str,
            project_id: str,
            start_image_path: str,
            end_image_path: str | None = None,
            aspect_ratio: str = "landscape",
            seed: int | None = None,
        ) -> dict:
            calls["generate_i2v"] = {
                "prompt": prompt,
                "project_id": project_id,
                "start_image_path": start_image_path,
                "end_image_path": end_image_path,
                "aspect_ratio": aspect_ratio,
                "seed": seed,
            }
            return {
                "operations": [
                    {
                        "operation": {
                            "name": "media-789",
                        }
                    }
                ],
            }

        async def close(self) -> None:
            calls["closed"] = True

    monkeypatch.setattr("core.videogen.adapters.flow_adapter.FlowAPIClient", FakeFlowAPIClient)

    adapter = FlowAdapter(
        account_id="acct-1",
        credentials={"cdp_url": "http://127.0.0.1:9444"},
    )

    result = await adapter.generate(
        GenerationRequest(
            prompt="Use the last frame to continue the restoration scene.",
            mode=GenerationMode.I2V,
            image_url="I:/tmp/seg0.last_frame.png",
            duration=10,
            aspect_ratio="9:16",
        )
    )

    assert result.status == "processing"
    assert result.job_id == "project-123:media-789"
    assert calls["generate_i2v"] == {
        "prompt": "Use the last frame to continue the restoration scene.",
        "project_id": "project-123",
        "start_image_path": "I:/tmp/seg0.last_frame.png",
        "end_image_path": None,
        "aspect_ratio": "9:16",
        "seed": None,
    }
    assert result.raw["model"] == "veo3.1"
    assert calls["closed"] is True


@pytest.mark.asyncio
async def test_flow_adapter_fails_fast_when_ai_credits_are_exhausted(monkeypatch):
    from core.videogen.adapters.flow_adapter import FlowAdapter

    calls: dict[str, object] = {}

    class FakeFlowAPIClient:
        def __init__(self, access_token: str, cdp_url: str | None = None):
            calls["client_init"] = {
                "access_token": access_token,
                "cdp_url": cdp_url,
            }

        @staticmethod
        async def get_token_from_cdp(cdp_url: str) -> str:
            return "token-from-cdp"

        async def get_credits(self) -> dict:
            calls["get_credits"] = True
            return {"credits": 0}

        async def create_project(self, title: str | None = None) -> str:
            calls["create_project_called"] = True
            return "project-should-not-run"

        async def generate_text_to_video(self, *args, **kwargs) -> dict:
            calls["generate_called"] = True
            return {"operations": []}

        async def close(self) -> None:
            calls["closed"] = True

    monkeypatch.setattr("core.videogen.adapters.flow_adapter.FlowAPIClient", FakeFlowAPIClient)

    adapter = FlowAdapter(
        account_id="acct-1",
        credentials={"cdp_url": "http://127.0.0.1:9444"},
    )

    result = await adapter.generate(
        GenerationRequest(
            prompt="Restore a rusty vise with dramatic sparks and before-after reveal.",
            mode=GenerationMode.T2V,
            duration=8,
            aspect_ratio="9:16",
        )
    )

    assert result.status == "failed"
    assert "credit" in (result.error or "").lower()
    assert calls["get_credits"] is True
    assert "create_project_called" not in calls
    assert "generate_called" not in calls
    assert calls["closed"] is True


@pytest.mark.asyncio
async def test_flow_adapter_does_not_treat_missing_credit_field_as_zero(monkeypatch):
    from core.videogen.adapters.flow_adapter import FlowAdapter

    calls: dict[str, object] = {}

    class FakeFlowAPIClient:
        def __init__(self, access_token: str, cdp_url: str | None = None):
            calls["client_init"] = {
                "access_token": access_token,
                "cdp_url": cdp_url,
            }

        @staticmethod
        async def get_token_from_cdp(cdp_url: str) -> str:
            return "token-from-cdp"

        async def get_credits(self) -> dict:
            return {"userPaygateTier": "PAYGATE_TIER_ONE"}

        async def create_project(self, title: str | None = None) -> str:
            calls["create_project_called"] = True
            return "project-123"

        async def generate_text_to_video(self, **kwargs) -> dict:
            calls["generate_called"] = True
            return {"operations": [{"operation": {"name": "media-456"}}]}

        async def close(self) -> None:
            calls["closed"] = True

    monkeypatch.setattr("core.videogen.adapters.flow_adapter.FlowAPIClient", FakeFlowAPIClient)

    adapter = FlowAdapter(
        account_id="acct-3",
        credentials={"cdp_url": "http://127.0.0.1:9446"},
    )

    result = await adapter.generate(
        GenerationRequest(
            prompt="Restore a rusty vise with dramatic sparks and before-after reveal.",
            mode=GenerationMode.T2V,
            duration=8,
            aspect_ratio="9:16",
        )
    )

    assert result.status == "processing"
    assert calls["create_project_called"] is True
    assert calls["generate_called"] is True
    assert calls["closed"] is True


@pytest.mark.asyncio
async def test_flow_adapter_account_scope_does_not_fallback_to_global_env(monkeypatch):
    from core.videogen.adapters.flow_adapter import FlowAdapter

    monkeypatch.setenv("FLOW_PLAYWRIGHT_CDP_URL", "http://127.0.0.1:9777")
    monkeypatch.setenv("FLOW_ACCESS_TOKEN", "global-token")

    adapter = FlowAdapter(
        account_id="acct-1",
        credentials={},
    )

    with pytest.raises(RuntimeError, match="account-scoped"):
        await adapter.generate(
            GenerationRequest(
                prompt="Restore a rusty vise with dramatic sparks and before-after reveal.",
                mode=GenerationMode.T2V,
                duration=8,
                aspect_ratio="9:16",
            )
        )


@pytest.mark.asyncio
async def test_flow_adapter_allows_global_env_for_ephemeral_operator_mode(monkeypatch):
    from core.videogen.adapters.flow_adapter import FlowAdapter

    calls: dict[str, object] = {}

    class FakeFlowAPIClient:
        def __init__(self, access_token: str, cdp_url: str | None = None):
            calls["client_init"] = {
                "access_token": access_token,
                "cdp_url": cdp_url,
            }

        async def get_credits(self) -> dict:
            return {"credits": 80}

        async def create_project(self, title: str | None = None) -> str:
            return "project-123"

        async def generate_text_to_video(self, **kwargs) -> dict:
            return {"operations": [{"operation": {"name": "media-456"}}]}

        async def close(self) -> None:
            calls["closed"] = True

    monkeypatch.setattr("core.videogen.adapters.flow_adapter.FlowAPIClient", FakeFlowAPIClient)
    monkeypatch.setenv("FLOW_PLAYWRIGHT_CDP_URL", "http://127.0.0.1:9777")
    monkeypatch.setenv("FLOW_ACCESS_TOKEN", "global-token")

    adapter = FlowAdapter(
        account_id="",
        credentials={},
    )

    result = await adapter.generate(
        GenerationRequest(
            prompt="Restore a rusty vise with dramatic sparks and before-after reveal.",
            mode=GenerationMode.T2V,
            duration=8,
            aspect_ratio="9:16",
        )
    )

    assert result.status == "processing"
    assert calls["client_init"] == {
        "access_token": "global-token",
        "cdp_url": "http://127.0.0.1:9777",
    }
    assert calls["closed"] is True


def test_flow_adapter_rewrites_loopback_cdp_url_for_container_runtime(monkeypatch):
    from core.videogen.adapters.flow_adapter import FlowAdapter

    monkeypatch.setenv("FLOW_DOCKER_HOST_GATEWAY", "192.168.65.254")
    monkeypatch.setattr(
        "core.videogen.adapters.flow_adapter.Path.exists",
        lambda self: True,
    )

    adapter = FlowAdapter(
        account_id="acct-1",
        credentials={"cdp_url": "http://127.0.0.1:9445"},
    )

    assert adapter._resolved_cdp_url() == "http://192.168.65.254:9445"


def test_flow_adapter_keeps_loopback_cdp_url_outside_container(monkeypatch):
    from core.videogen.adapters.flow_adapter import FlowAdapter

    monkeypatch.delenv("FLOW_DOCKER_HOST_GATEWAY", raising=False)
    monkeypatch.setattr(
        "core.videogen.adapters.flow_adapter.Path.exists",
        lambda self: False,
    )

    adapter = FlowAdapter(
        account_id="acct-1",
        credentials={"cdp_url": "http://127.0.0.1:9445"},
    )

    assert adapter._resolved_cdp_url() == "http://127.0.0.1:9445"
