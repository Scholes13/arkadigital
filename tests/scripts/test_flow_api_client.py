from __future__ import annotations

import runpy
from typing import Any

import httpx
import pytest

from scripts.flow_api_client import FlowAPIClient, FlowAuthError, FlowSurfaceStateError


@pytest.mark.asyncio
async def test_get_token_from_cdp_falls_back_to_raw_devtools(monkeypatch):
    async def _playwright(cdp_url: str) -> str:
        raise RuntimeError("connect_over_cdp timeout")

    async def _raw(cdp_url: str) -> str:
        return "token-from-raw-cdp"

    monkeypatch.setattr(FlowAPIClient, "_get_token_from_cdp_playwright", staticmethod(_playwright))
    monkeypatch.setattr(FlowAPIClient, "_get_token_from_cdp_raw", staticmethod(_raw))

    token = await FlowAPIClient.get_token_from_cdp("http://127.0.0.1:9445")

    assert token == "token-from-raw-cdp"


@pytest.mark.asyncio
async def test_create_project_via_cdp_falls_back_to_raw_devtools(monkeypatch):
    async def _playwright(self, title: str) -> str | None:
        raise RuntimeError("connect_over_cdp timeout")

    async def _raw(self, title: str) -> str | None:
        return "project-from-raw-cdp"

    monkeypatch.setattr(FlowAPIClient, "_create_project_via_cdp_playwright", _playwright)
    monkeypatch.setattr(FlowAPIClient, "_create_project_via_cdp_raw", _raw)

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    project_id = await client._create_project_via_cdp("Browser Profile 2 Trial")

    assert project_id == "project-from-raw-cdp"
    await client.close()


@pytest.mark.asyncio
async def test_create_project_reuses_current_browser_project_after_http_401(monkeypatch):
    request = httpx.Request("POST", "https://labs.google/fx/api/trpc/project.createProject")
    response = httpx.Response(401, request=request)

    async def _post(*args, **kwargs):
        raise httpx.HTTPStatusError("Unauthorized", request=request, response=response)

    async def _create_project_via_cdp(self, title: str) -> str:
        return ""

    async def _get_current_project_id_from_cdp(self) -> str | None:
        return "existing-project-123"

    async def _get_current_body_excerpt_from_cdp(self) -> str:
        return "Apa yang ingin Anda buat? Video crop_9_16 x1 arrow_forward Buat"

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9446")
    monkeypatch.setattr(client.client, "post", _post)
    monkeypatch.setattr(FlowAPIClient, "_create_project_via_cdp", _create_project_via_cdp)
    monkeypatch.setattr(FlowAPIClient, "_get_current_project_id_from_cdp", _get_current_project_id_from_cdp)
    monkeypatch.setattr(FlowAPIClient, "_get_current_body_excerpt_from_cdp", _get_current_body_excerpt_from_cdp)

    project_id = await client.create_project("Browser Profile 3 Trial")

    assert project_id == "existing-project-123"
    await client.close()


@pytest.mark.asyncio
async def test_create_project_raises_auth_error_when_no_browser_project_available(monkeypatch):
    request = httpx.Request("POST", "https://labs.google/fx/api/trpc/project.createProject")
    response = httpx.Response(401, request=request)

    async def _post(*args, **kwargs):
        raise httpx.HTTPStatusError("Unauthorized", request=request, response=response)

    async def _create_project_via_cdp(self, title: str) -> str:
        return ""

    async def _get_current_project_id_from_cdp(self) -> str | None:
        return None

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9446")
    monkeypatch.setattr(client.client, "post", _post)
    monkeypatch.setattr(FlowAPIClient, "_create_project_via_cdp", _create_project_via_cdp)
    monkeypatch.setattr(FlowAPIClient, "_get_current_project_id_from_cdp", _get_current_project_id_from_cdp)

    with pytest.raises(FlowAuthError, match="HTTP 401"):
        await client.create_project("Browser Profile 3 Trial")

    await client.close()


@pytest.mark.asyncio
async def test_create_project_rejects_scene_builder_surface_when_reusing_current_project(monkeypatch):
    request = httpx.Request("POST", "https://labs.google/fx/api/trpc/project.createProject")
    response = httpx.Response(401, request=request)

    async def _post(*args, **kwargs):
        raise httpx.HTTPStatusError("Unauthorized", request=request, response=response)

    async def _create_project_via_cdp(self, title: str) -> str:
        return ""

    async def _get_current_project_id_from_cdp(self) -> str | None:
        return "existing-project-123"

    async def _get_current_body_excerpt_from_cdp(self) -> str:
        return "Mulai berkreasi atau lepaskan media Mulai Akhir"

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9446")
    monkeypatch.setattr(client.client, "post", _post)
    monkeypatch.setattr(FlowAPIClient, "_create_project_via_cdp", _create_project_via_cdp)
    monkeypatch.setattr(FlowAPIClient, "_get_current_project_id_from_cdp", _get_current_project_id_from_cdp)
    monkeypatch.setattr(FlowAPIClient, "_get_current_body_excerpt_from_cdp", _get_current_body_excerpt_from_cdp)

    with pytest.raises(FlowSurfaceStateError, match="SceneBuilder/media mode"):
        await client.create_project("Browser Profile 3 Trial")

    await client.close()


@pytest.mark.asyncio
async def test_generate_via_cdp_falls_back_to_raw_devtools(monkeypatch):
    async def _playwright(self, *args, **kwargs) -> dict:
        raise RuntimeError("connect_over_cdp timeout")

    async def _raw(self, *args, **kwargs) -> dict:
        return {
            "operations": [
                {"operation": {"name": "media-123"}},
            ],
            "remainingCredits": 60,
        }

    monkeypatch.setattr(FlowAPIClient, "_generate_via_cdp_playwright", _playwright)
    monkeypatch.setattr(FlowAPIClient, "_generate_via_cdp_raw", _raw)

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    result = await client._generate_via_cdp(
        "restore a rusty vise",
        "project-1",
        "VIDEO_ASPECT_RATIO_PORTRAIT",
        "veo_3_1_t2v_fast",
        "batch-1",
        ";123",
        4321,
    )

    assert result["operations"][0]["operation"]["name"] == "media-123"
    await client.close()


@pytest.mark.asyncio
async def test_generate_via_cdp_uses_playwright_after_raw_functional_failure(monkeypatch):
    async def _raw(self, *args, **kwargs) -> dict:
        return {"error": "Generate request not captured. Check browser."}

    async def _playwright(self, *args, **kwargs) -> dict:
        return {
            "operations": [
                {"operation": {"name": "media-456"}},
            ],
        }

    monkeypatch.setattr(FlowAPIClient, "_generate_via_cdp_raw", _raw)
    monkeypatch.setattr(FlowAPIClient, "_generate_via_cdp_playwright", _playwright)

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    result = await client._generate_via_cdp(
        "restore a rusty vise",
        "project-1",
        "VIDEO_ASPECT_RATIO_PORTRAIT",
        "veo_3_1_t2v_fast",
        "batch-1",
        ";123",
        4321,
    )

    assert result["operations"][0]["operation"]["name"] == "media-456"
    await client.close()


@pytest.mark.asyncio
async def test_generate_via_cdp_uses_playwright_when_raw_reports_image_mode(monkeypatch):
    async def _raw(self, *args, **kwargs) -> dict:
        return {"error": "Flow surface stayed in image mode."}

    async def _playwright(self, *args, **kwargs) -> dict:
        return {
            "operations": [
                {"operation": {"name": "media-789"}},
            ],
        }

    monkeypatch.setattr(FlowAPIClient, "_generate_via_cdp_raw", _raw)
    monkeypatch.setattr(FlowAPIClient, "_generate_via_cdp_playwright", _playwright)

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    result = await client._generate_via_cdp(
        "restore a rusty vise",
        "project-1",
        "VIDEO_ASPECT_RATIO_PORTRAIT",
        "veo_3_1_t2v_fast",
        "batch-1",
        ";123",
        4321,
    )

    assert result["operations"][0]["operation"]["name"] == "media-789"
    await client.close()


@pytest.mark.asyncio
async def test_generate_via_cdp_prefers_playwright_before_raw(monkeypatch):
    calls: list[str] = []

    async def _playwright(self, *args, **kwargs) -> dict:
        calls.append("playwright")
        return {
            "operations": [
                {"operation": {"name": "media-playwright-first"}},
            ],
        }

    async def _raw(self, *args, **kwargs) -> dict:
        calls.append("raw")
        return {
            "operations": [
                {"operation": {"name": "media-raw-should-not-run"}},
            ],
        }

    monkeypatch.setattr(FlowAPIClient, "_generate_via_cdp_playwright", _playwright)
    monkeypatch.setattr(FlowAPIClient, "_generate_via_cdp_raw", _raw)

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    result = await client._generate_via_cdp(
        "restore a rusty vise",
        "project-1",
        "VIDEO_ASPECT_RATIO_PORTRAIT",
        "veo_3_1_t2v_fast",
        "batch-1",
        ";123",
        4321,
    )

    assert result["operations"][0]["operation"]["name"] == "media-playwright-first"
    assert calls == ["playwright"]
    await client.close()


@pytest.mark.asyncio
async def test_generate_image_to_video_falls_back_to_raw_devtools(monkeypatch):
    async def _playwright(self, *args, **kwargs) -> dict:
        raise RuntimeError("connect_over_cdp timeout")

    async def _raw(self, *args, **kwargs) -> dict:
        return {
            "operations": [
                {"operation": {"name": "media-i2v-123"}},
            ],
        }

    monkeypatch.setattr(FlowAPIClient, "_generate_image_to_video_via_cdp_playwright", _playwright)
    monkeypatch.setattr(FlowAPIClient, "_generate_image_to_video_via_cdp_raw", _raw)

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    result = await client.generate_image_to_video(
        prompt="continue the restoration shot",
        project_id="project-1",
        start_image_path="I:/tmp/last_frame.png",
        aspect_ratio="9:16",
    )

    assert result["operations"][0]["operation"]["name"] == "media-i2v-123"
    await client.close()


@pytest.mark.asyncio
async def test_get_media_url_via_cdp_falls_back_to_raw_devtools(monkeypatch):
    async def _playwright(self, media_name: str) -> str | None:
        raise RuntimeError("connect_over_cdp timeout")

    async def _raw(self, media_name: str) -> str | None:
        return "https://storage.googleapis.com/fake-signed-url"

    monkeypatch.setattr(FlowAPIClient, "_get_media_url_via_cdp_playwright", _playwright)
    monkeypatch.setattr(FlowAPIClient, "_get_media_url_via_cdp_raw", _raw)

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    media_url = await client._get_media_url_via_cdp("media-123")

    assert media_url == "https://storage.googleapis.com/fake-signed-url"
    await client.close()


@pytest.mark.asyncio
async def test_get_media_url_uses_edit_page_fallback_when_redirect_lookup_returns_none(monkeypatch):
    async def _raw(self, media_name: str) -> str | None:
        return None

    async def _playwright(self, media_name: str) -> str | None:
        return None

    async def _edit_page(self, media_name: str, project_id: str) -> str | None:
        assert media_name == "media-123"
        assert project_id == "project-123"
        return "https://storage.googleapis.com/from-edit-page"

    monkeypatch.setattr(FlowAPIClient, "_get_media_url_via_cdp_raw", _raw)
    monkeypatch.setattr(FlowAPIClient, "_get_media_url_via_cdp_playwright", _playwright)
    monkeypatch.setattr(FlowAPIClient, "_get_media_url_via_edit_page", _edit_page)

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    media_url = await client.get_media_url("media-123", project_id="project-123")

    assert media_url == "https://storage.googleapis.com/from-edit-page"
    await client.close()


@pytest.mark.asyncio
async def test_get_media_url_via_cdp_playwright_uses_browser_cookies_for_redirect(monkeypatch):
    class FakeContext:
        def __init__(self):
            self.pages = []

        async def cookies(self, url: str):
            assert url == "https://labs.google"
            return [
                {"name": "__Secure-next-auth.session-token", "value": "session-cookie"},
                {"name": "EMAIL", "value": "user@example.com"},
            ]

    class FakeBrowser:
        def __init__(self):
            self.contexts = [FakeContext()]

        async def close(self) -> None:
            return None

    class FakeChromium:
        async def connect_over_cdp(self, cdp_url: str):
            assert cdp_url == "http://127.0.0.1:9445"
            return FakeBrowser()

    class FakePlaywright:
        def __init__(self):
            self.chromium = FakeChromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

    class FakeResponse:
        status_code = 307
        headers = {"location": "https://storage.googleapis.com/final-signed-url"}
        text = ""

    class FakeHTTPClient:
        def __init__(self, *args, **kwargs):
            self.kwargs = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def aclose(self):
            return None

        async def get(self, url: str, cookies: dict[str, str]):
            assert "media.getMediaUrlRedirect?name=media-123" in url
            assert cookies["__Secure-next-auth.session-token"] == "session-cookie"
            assert cookies["EMAIL"] == "user@example.com"
            return FakeResponse()

    monkeypatch.setattr("playwright.async_api.async_playwright", lambda: FakePlaywright())
    monkeypatch.setattr("httpx.AsyncClient", FakeHTTPClient)

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    media_url = await client._get_media_url_via_cdp_playwright("media-123")

    assert media_url == "https://storage.googleapis.com/final-signed-url"
    await client.close()


@pytest.mark.asyncio
async def test_get_media_url_via_edit_page_prefers_loaded_video_stream_url(monkeypatch):
    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def send(self, method: str, params: dict[str, object] | None = None):
            assert method == "Page.navigate"
            assert "project/project-123/edit/workflow-123" in str((params or {}).get("url") or "")
            return {"result": {}}

        async def wait_for_event(self, predicate, *, timeout_seconds: int):
            event = {
                "method": "Network.responseReceived",
                "params": {
                    "response": {
                        "url": "https://storage.googleapis.com/ai-sandbox-videofx/video/media-123",
                        "status": 206,
                    }
                },
            }
            assert predicate(event) is True
            return event

    async def _check_status(self, media_name: str, project_id: str):
        assert media_name == "media-123"
        assert project_id == "project-123"
        return {"media": [{"workflowId": "workflow-123"}]}

    async def _sleep(delay: float):
        return None

    monkeypatch.setattr("scripts.flow_api_client.open_flow_cdp_session", lambda cdp_url: FakeSession())
    monkeypatch.setattr(FlowAPIClient, "check_status", _check_status)
    monkeypatch.setattr("scripts.flow_api_client.asyncio.sleep", _sleep)

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    media_url = await client._get_media_url_via_edit_page("media-123", "project-123")

    assert media_url == "https://storage.googleapis.com/ai-sandbox-videofx/video/media-123"
    await client.close()


def test_flow_api_client_script_loads_via_run_path():
    module_globals = runpy.run_path("scripts/flow_api_client.py", run_name="flow_api_client_test")
    assert "FlowAPIClient" in module_globals


def test_generate_button_token_preferences_prioritize_submit_over_add():
    preferred = FlowAPIClient._preferred_generate_button_tokens()
    excluded = FlowAPIClient._excluded_generate_button_tokens()

    assert "arrow_forward" in preferred
    assert "generate" in preferred
    assert "add_2" in excluded
    assert "media" in excluded


def test_generate_button_score_prefers_arrow_forward_submit_over_add():
    submit_score = FlowAPIClient._score_generate_button_candidate(
        {
            "text": "arrow_forwardBuat",
            "ariaLabel": None,
            "testId": None,
            "disabled": False,
        }
    )
    add_score = FlowAPIClient._score_generate_button_candidate(
        {
            "text": "add_2Buat",
            "ariaLabel": None,
            "testId": None,
            "disabled": False,
        }
    )

    assert submit_score > add_score
    assert submit_score > 0
    assert add_score <= 0


def test_surface_ready_when_video_controls_are_visible():
    ready = FlowAPIClient._page_surface_ready_for_video_generation(
        [
            {
                "tag": "DIV",
                "role": "textbox",
                "text": "Apa yang ingin Anda buat?",
                "contentEditable": "true",
                "visible": True,
            },
            {
                "tag": "BUTTON",
                "text": "Videocrop_9_16x1",
                "ariaLabel": None,
                "testId": None,
                "disabled": False,
                "visible": True,
            },
            {
                "tag": "BUTTON",
                "text": "Mulai",
                "ariaLabel": None,
                "testId": None,
                "disabled": False,
                "visible": True,
            },
            {
                "tag": "BUTTON",
                "text": "Akhir",
                "ariaLabel": None,
                "testId": None,
                "disabled": False,
                "visible": True,
            },
            {
                "tag": "BUTTON",
                "text": "arrow_forwardBuat",
                "ariaLabel": None,
                "testId": None,
                "disabled": False,
                "visible": True,
            },
        ]
    )

    assert ready is True


def test_surface_not_ready_for_image_mode_even_with_submit():
    ready = FlowAPIClient._page_surface_ready_for_video_generation(
        [
            {
                "tag": "DIV",
                "role": "textbox",
                "text": "Apa yang ingin Anda buat?",
                "contentEditable": "true",
                "visible": True,
            },
            {
                "tag": "BUTTON",
                "text": "Nano Banana 2crop_16_9x2",
                "ariaLabel": None,
                "testId": None,
                "disabled": False,
                "visible": True,
            },
            {
                "tag": "BUTTON",
                "text": "arrow_forwardBuat",
                "ariaLabel": None,
                "testId": None,
                "disabled": False,
                "visible": True,
            },
        ]
    )

    assert ready is False


def test_surface_not_ready_without_visible_submit_button():
    ready = FlowAPIClient._page_surface_ready_for_video_generation(
        [
            {
                "tag": "DIV",
                "role": "textbox",
                "text": "Apa yang ingin Anda buat?",
                "contentEditable": "true",
                "visible": True,
            },
            {
                "tag": "BUTTON",
                "text": "Videocrop_9_16x1",
                "ariaLabel": None,
                "testId": None,
                "disabled": False,
                "visible": True,
            },
            {
                "tag": "BUTTON",
                "text": "Mulai",
                "ariaLabel": None,
                "testId": None,
                "disabled": False,
                "visible": True,
            },
            {
                "tag": "BUTTON",
                "text": "Akhir",
                "ariaLabel": None,
                "testId": None,
                "disabled": False,
                "visible": True,
            },
        ]
    )

    assert ready is False


def test_response_log_detects_image_generation():
    assert FlowAPIClient._response_log_indicates_image_generation(
        [{"url": "https://aisandbox-pa.googleapis.com/v1/flowMedia:batchGenerateImages"}]
    )
    assert not FlowAPIClient._response_log_indicates_image_generation(
        [{"url": "https://aisandbox-pa.googleapis.com/v1/video:batchAsyncGenerateVideoText"}]
    )


def test_surface_wait_hint_detects_loading_state():
    should_wait = FlowAPIClient._should_wait_for_generation_surface(
        "M\ne\nm\nu\na\nt\nâ€¦",
        [
            {
                "tag": "TEXTAREA",
                "role": None,
                "text": "",
                "contentEditable": None,
                "visible": False,
            }
        ],
    )

    assert should_wait is True


def test_flow_aspect_label_maps_provider_aspect_to_ui_label():
    assert FlowAPIClient._flow_aspect_label("VIDEO_ASPECT_RATIO_PORTRAIT") == "9:16"
    assert FlowAPIClient._flow_aspect_label("VIDEO_ASPECT_RATIO_LANDSCAPE") == "16:9"
    assert FlowAPIClient._flow_aspect_label("VIDEO_ASPECT_RATIO_SQUARE") == "1:1"


@pytest.mark.asyncio
async def test_generate_via_cdp_raw_uses_trusted_surface_sequence(monkeypatch):
    calls: list[tuple[str, Any]] = []

    class FakeSession:
        async def __aenter__(self):
            calls.append(("enter", None))
            return self

        async def __aexit__(self, exc_type, exc, tb):
            calls.append(("exit", None))

        async def open_project(self, project_id: str) -> None:
            calls.append(("open_project", project_id))

        async def ensure_video_generation_surface(
            self,
            *,
            aspect_label: str,
            multiplier_label: str,
        ) -> None:
            calls.append(
                (
                    "ensure_video_generation_surface",
                    {
                        "aspect_label": aspect_label,
                        "multiplier_label": multiplier_label,
                    },
                )
            )

        async def dismiss_transient_overlays(self) -> None:
            calls.append(("dismiss_transient_overlays", None))

        async def set_prompt_text(self, prompt: str) -> None:
            calls.append(("set_prompt_text", prompt))

        async def click_generate_button(self) -> None:
            calls.append(("click_generate_button", None))

        async def wait_for_generate_response(self, *, timeout_seconds: int) -> dict[str, Any] | None:
            calls.append(("wait_for_generate_response", timeout_seconds))
            return {
                "operations": [{"operation": {"name": "media-raw-123"}}],
                "remainingCredits": 70,
            }

    def _open_session(cdp_url: str) -> FakeSession:
        calls.append(("open_session", cdp_url))
        return FakeSession()

    monkeypatch.setattr("scripts.flow_api_client.open_flow_cdp_session", _open_session)

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    result = await client._generate_via_cdp_raw(
        "restore a rusty vise",
        "project-1",
        "VIDEO_ASPECT_RATIO_PORTRAIT",
        "veo_3_1_t2v_fast",
        "batch-1",
        ";123",
        4321,
    )

    assert result["operations"][0]["operation"]["name"] == "media-raw-123"
    assert calls == [
        ("open_session", "http://127.0.0.1:9445"),
        ("enter", None),
        ("open_project", "project-1"),
        (
            "ensure_video_generation_surface",
            {
                "aspect_label": "9:16",
                "multiplier_label": "x1",
            },
        ),
        ("dismiss_transient_overlays", None),
        ("set_prompt_text", "restore a rusty vise"),
        ("click_generate_button", None),
        ("wait_for_generate_response", 45),
        ("exit", None),
    ]
    await client.close()


@pytest.mark.asyncio
async def test_generate_via_cdp_raw_returns_debug_error_when_network_capture_missing(monkeypatch):
    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def open_project(self, project_id: str) -> None:
            return None

        async def ensure_video_generation_surface(
            self,
            *,
            aspect_label: str,
            multiplier_label: str,
        ) -> None:
            return None

        async def dismiss_transient_overlays(self) -> None:
            return None

        async def set_prompt_text(self, prompt: str) -> None:
            return None

        async def click_generate_button(self) -> None:
            return None

        async def wait_for_generate_response(self, *, timeout_seconds: int) -> dict[str, Any] | None:
            return None

    monkeypatch.setattr(
        "scripts.flow_api_client.open_flow_cdp_session",
        lambda cdp_url: FakeSession(),
    )

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    result = await client._generate_via_cdp_raw(
        "restore a rusty vise",
        "project-1",
        "VIDEO_ASPECT_RATIO_PORTRAIT",
        "veo_3_1_t2v_fast",
        "batch-1",
        ";123",
        4321,
    )

    assert result["error"] == "Generate request not captured. Check browser."
    assert result["debug"] == {
        "project_id": "project-1",
        "aspect": "9:16",
        "multiplier": "x1",
    }
    await client.close()


@pytest.mark.asyncio
async def test_generate_via_cdp_playwright_returns_image_mode_error_when_only_image_response_seen(monkeypatch):
    class FakeResponse:
        def __init__(self, url: str, status: int, body: str):
            self.url = url
            self.status = status
            self._body = body

        async def text(self) -> str:
            return self._body

    class FakeLocator:
        def __init__(self, text: str = ""):
            self._text = text

        @property
        def first(self):
            return self

        async def count(self) -> int:
            return 1

        async def is_visible(self, timeout: int | None = None) -> bool:
            return True

        async def click(self, timeout: int | None = None, force: bool = False) -> None:
            return None

        def filter(self, **kwargs):
            return self

        def nth(self, index: int):
            return self

    class FakeKeyboard:
        async def press(self, key: str) -> None:
            return None

        async def type(self, text: str, delay: int | None = None) -> None:
            return None

    class FakePage:
        def __init__(self):
            self._response_cb = None
            self.keyboard = FakeKeyboard()
            self._expected_response = None

        @property
        def url(self) -> str:
            return "https://labs.google/fx/id/tools/flow/project/project-1"

        async def goto(self, url: str, wait_until: str | None = None, timeout: int | None = None) -> None:
            return None

        async def wait_for_timeout(self, ms: int) -> None:
            if self._response_cb and ms >= 1000:
                await self._emit_response(
                    FakeResponse(
                        "https://aisandbox-pa.googleapis.com/v1/flowMedia:batchGenerateImages",
                        200,
                        '{"ok": true}',
                    )
                )

        def expect_response(self, predicate, timeout: int | None = None):
            page = self

            class _Expectation:
                def __init__(self):
                    self.value = None

                async def __aenter__(self):
                    page._expected_response = self
                    return self

                async def __aexit__(self, exc_type, exc, tb):
                    page._expected_response = None
                    return None

            return _Expectation()

        def on(self, event: str, callback) -> None:
            if event == "response":
                self._response_cb = callback

        def remove_listener(self, event: str, callback) -> None:
            if event == "response" and self._response_cb == callback:
                self._response_cb = None

        def locator(self, selector: str):
            return FakeLocator(selector)

        async def evaluate(self, expression: str):
            if "document.body" in expression:
                return "Apa yang ingin Anda buat?\nVideo\ncrop_9_16\nx1\narrow_forward\nBuat"
            if "document.querySelectorAll('button')" in expression:
                return [
                    {
                        "index": 0,
                        "text": "arrow_forwardBuat",
                        "ariaLabel": None,
                        "type": "button",
                        "disabled": False,
                        "visible": True,
                        "className": "",
                        "testId": None,
                    }
                ]
            if "selectors = '[role=\"textbox\"" in expression:
                return [
                    {
                        "tag": "DIV",
                        "role": "textbox",
                        "text": "Apa yang ingin Anda buat?",
                        "contentEditable": "true",
                        "visible": True,
                    },
                    {
                        "tag": "BUTTON",
                        "role": None,
                        "text": "Videocrop_9_16x1",
                        "contentEditable": None,
                        "visible": True,
                    },
                    {
                        "tag": "BUTTON",
                        "role": None,
                        "text": "arrow_forwardBuat",
                        "contentEditable": None,
                        "visible": True,
                    },
                ]
            return None

        async def _emit_response(self, response):
            if self._response_cb:
                self._response_cb(response)
            if self._expected_response and "batchAsyncGenerateVideo" in response.url and response.status == 200:
                self._expected_response.value = response

    class FakeContext:
        def __init__(self):
            self.pages = [FakePage()]

    class FakeBrowser:
        def __init__(self):
            self.contexts = [FakeContext()]

        async def close(self) -> None:
            return None

    class FakeChromium:
        async def connect_over_cdp(self, cdp_url: str):
            return FakeBrowser()

    class FakePlaywright:
        def __init__(self):
            self.chromium = FakeChromium()

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

    monkeypatch.setattr("playwright.async_api.async_playwright", lambda: FakePlaywright())

    client = FlowAPIClient(access_token="token", cdp_url="http://127.0.0.1:9445")

    result = await client._generate_via_cdp_playwright(
        "restore a rusty vise",
        "project-1",
        "VIDEO_ASPECT_RATIO_PORTRAIT",
        "veo_3_1_t2v_fast",
        "batch-1",
        ";123",
        4321,
    )

    assert result["error"] == "Flow surface stayed in image mode."
    assert result["debug"]["aspect"] == "9:16"
    assert result["debug"]["multiplier"] == "x1"
    await client.close()


def test_text_to_video_expression_hooks_fetch_and_xhr():
    expression = FlowAPIClient._build_text_to_video_expression(
        prompt="restore a rusty vise",
        project_id="project-1",
    )

    assert "window.fetch" in expression
    assert "XMLHttpRequest" in expression
    assert "arrow_forward" in expression
    assert "add_2" in expression
    assert "InputEvent" in expression
    assert "execCommand('insertText'" in expression
    assert "requestLog" in expression
    assert "videocrop_16_9x1" in expression
    assert "nano banana" in expression
