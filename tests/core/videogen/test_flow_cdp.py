from __future__ import annotations

import pytest

from core.videogen.flow_cdp import FlowCDPSession, _is_expected_flow_url


def test_expected_flow_url_matches_flow_pages():
    assert _is_expected_flow_url("https://labs.google/fx/id/tools/flow")
    assert _is_expected_flow_url("https://labs.google/fx/id/tools/flow/project/123")
    assert not _is_expected_flow_url("https://example.com/not-flow")


def test_score_click_candidate_prefers_button_over_large_container():
    session = FlowCDPSession("http://127.0.0.1:9446")

    large_div_score = session._score_click_candidate(
        {
            "tag": "DIV",
            "role": None,
            "text": "settings_2Lihat Setelan Petak Kartu " * 20,
            "ariaLabel": None,
        },
        include_tokens=("settings_2", "setelan petak kartu"),
        exact_text=None,
    )
    button_score = session._score_click_candidate(
        {
            "tag": "BUTTON",
            "role": None,
            "text": "settings_2Lihat Setelan Petak Kartu",
            "ariaLabel": None,
        },
        include_tokens=("settings_2", "setelan petak kartu"),
        exact_text=None,
    )

    assert button_score > large_div_score


@pytest.mark.asyncio
async def test_wait_until_surface_ready_retries_through_loading_state(monkeypatch):
    session = FlowCDPSession("http://127.0.0.1:9445")
    values = iter(
        [
            "M\ne\nm\nu\na\nt\n…",
            "M e m u a t …",
            "Apa yang ingin Anda buat?\nVideo\ncrop_9_16\nx1",
        ]
    )
    sleeps: list[float] = []

    async def _evaluate(expression: str, **kwargs):
        return next(values)

    async def _sleep(delay: float):
        sleeps.append(delay)

    monkeypatch.setattr(session, "evaluate", _evaluate)
    monkeypatch.setattr("core.videogen.flow_cdp.asyncio.sleep", _sleep)

    body = await session.wait_until_surface_ready(timeout_seconds=5)

    assert body == "Apa yang ingin Anda buat?\nVideo\ncrop_9_16\nx1"
    assert sleeps == [0.5, 0.5]


@pytest.mark.asyncio
async def test_wait_for_generate_response_waits_for_loading_finished_before_reading_body(monkeypatch):
    session = FlowCDPSession("http://127.0.0.1:9445")
    events = [
        {
            "method": "Network.responseReceived",
            "params": {
                "requestId": "request-1",
                "response": {
                    "url": "https://aisandbox-pa.googleapis.com/v1/video:batchAsyncGenerateVideoText",
                    "status": 200,
                },
            },
        },
        {
            "method": "Network.loadingFinished",
            "params": {
                "requestId": "request-1",
            },
        },
    ]
    waits: list[tuple[int, str]] = []
    sends: list[tuple[str, dict]] = []

    async def _wait_for_event(predicate, *, timeout_seconds: int):
        event = events.pop(0)
        waits.append((timeout_seconds, event["method"]))
        assert predicate(event) is True
        return event

    async def _send(method: str, params: dict | None = None):
        sends.append((method, params or {}))
        return {
            "result": {
                "body": '{"operations":[{"operation":{"name":"media-123"}}],"remainingCredits":50}',
                "base64Encoded": False,
            }
        }

    monkeypatch.setattr(session, "wait_for_event", _wait_for_event)
    monkeypatch.setattr(session, "send", _send)

    payload = await session.wait_for_generate_response(timeout_seconds=45)

    assert payload["operations"][0]["operation"]["name"] == "media-123"
    assert waits == [
        (45, "Network.responseReceived"),
        (45, "Network.loadingFinished"),
    ]
    assert sends == [("Network.getResponseBody", {"requestId": "request-1"})]


@pytest.mark.asyncio
async def test_wait_for_generate_response_accepts_generic_generate_url(monkeypatch):
    session = FlowCDPSession("http://127.0.0.1:9445")

    async def _wait_for_event(predicate, *, timeout_seconds: int):
        event = {
            "method": "Network.responseReceived",
            "params": {
                "requestId": "request-2",
                "response": {
                    "url": "https://aisandbox-pa.googleapis.com/v1/video:batchAsyncGenerateVideo",
                    "status": 200,
                },
            },
        }
        assert predicate(event) is True
        return event

    async def _send(method: str, params: dict | None = None):
        if method == "Network.getResponseBody":
            return {
                "result": {
                    "body": '{"operations":[{"operation":{"name":"media-456"}}]}',
                    "base64Encoded": False,
                }
            }
        return {"result": {}}

    call_count = 0

    async def _wait_side_effect(predicate, *, timeout_seconds: int):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return await _wait_for_event(predicate, timeout_seconds=timeout_seconds)
        event = {
            "method": "Network.loadingFinished",
            "params": {"requestId": "request-2"},
        }
        assert predicate(event) is True
        return event

    monkeypatch.setattr(session, "wait_for_event", _wait_side_effect)
    monkeypatch.setattr(session, "send", _send)

    payload = await session.wait_for_generate_response(timeout_seconds=45)

    assert payload["operations"][0]["operation"]["name"] == "media-456"


@pytest.mark.asyncio
async def test_set_prompt_text_prefers_input_insert_when_prompt_commits(monkeypatch):
    session = FlowCDPSession("http://127.0.0.1:9446")
    calls: list[tuple[str, object]] = []

    async def _focus_prompt_input():
        calls.append(("focus", None))

    async def _read_prompt_text() -> str:
        calls.append(("read", None))
        return "uji prompt restorasi singkat"

    async def _set_prompt_text_via_dom(prompt: str) -> bool:
        calls.append(("dom", prompt))
        return True

    async def _send(method: str, params: dict | None = None):
        calls.append(("send", method))
        return {"result": {}}

    monkeypatch.setattr(session, "_focus_prompt_input", _focus_prompt_input)
    monkeypatch.setattr(session, "_read_prompt_text", _read_prompt_text)
    monkeypatch.setattr(session, "_set_prompt_text_via_dom", _set_prompt_text_via_dom)
    monkeypatch.setattr(session, "send", _send)

    await session.set_prompt_text("uji prompt restorasi singkat")

    assert calls == [
        ("focus", None),
        ("send", "Input.insertText"),
        ("read", None),
    ]


@pytest.mark.asyncio
async def test_set_prompt_text_falls_back_to_dom_when_input_insert_does_not_commit(monkeypatch):
    session = FlowCDPSession("http://127.0.0.1:9446")
    calls: list[tuple[str, object]] = []

    async def _focus_prompt_input():
        calls.append(("focus", None))

    async def _read_prompt_text() -> str:
        calls.append(("read", None))
        return "Apa yang ingin Anda buat?"

    async def _set_prompt_text_via_dom(prompt: str) -> bool:
        calls.append(("dom", prompt))
        return True

    async def _send(method: str, params: dict | None = None):
        calls.append(("send", method))
        return {"result": {}}

    monkeypatch.setattr(session, "_focus_prompt_input", _focus_prompt_input)
    monkeypatch.setattr(session, "_read_prompt_text", _read_prompt_text)
    monkeypatch.setattr(session, "_set_prompt_text_via_dom", _set_prompt_text_via_dom)
    monkeypatch.setattr(session, "send", _send)

    await session.set_prompt_text("ab")

    assert calls == [
        ("focus", None),
        ("send", "Input.insertText"),
        ("read", None),
        ("dom", "ab"),
    ]


@pytest.mark.asyncio
async def test_set_prompt_text_falls_back_to_key_events_when_insert_and_dom_both_fail(monkeypatch):
    session = FlowCDPSession("http://127.0.0.1:9446")
    calls: list[tuple[str, object]] = []

    async def _focus_prompt_input():
        calls.append(("focus", None))

    async def _read_prompt_text() -> str:
        calls.append(("read", None))
        return "Apa yang ingin Anda buat?"

    async def _set_prompt_text_via_dom(prompt: str) -> bool:
        calls.append(("dom", prompt))
        return False

    async def _send(method: str, params: dict | None = None):
        calls.append(("send", method))
        return {"result": {}}

    async def _sleep(delay: float):
        calls.append(("sleep", delay))

    monkeypatch.setattr(session, "_focus_prompt_input", _focus_prompt_input)
    monkeypatch.setattr(session, "_read_prompt_text", _read_prompt_text)
    monkeypatch.setattr(session, "_set_prompt_text_via_dom", _set_prompt_text_via_dom)
    monkeypatch.setattr(session, "send", _send)
    monkeypatch.setattr("core.videogen.flow_cdp.asyncio.sleep", _sleep)

    await session.set_prompt_text("ab")

    assert calls == [
        ("focus", None),
        ("send", "Input.insertText"),
        ("read", None),
        ("dom", "ab"),
        ("send", "Input.dispatchKeyEvent"),
        ("send", "Input.dispatchKeyEvent"),
        ("send", "Input.dispatchKeyEvent"),
        ("send", "Input.dispatchKeyEvent"),
        ("sleep", 0.3),
    ]


@pytest.mark.asyncio
async def test_click_generate_button_uses_trusted_candidate_click(monkeypatch):
    session = FlowCDPSession("http://127.0.0.1:9446")
    calls: list[tuple[str, object]] = []

    async def _click_best_candidate(*, include_tokens, exclude_tokens=(), exact_text=None):
        calls.append(
            (
                "click_best_candidate",
                {
                    "include_tokens": include_tokens,
                    "exclude_tokens": exclude_tokens,
                    "exact_text": exact_text,
                },
            )
        )
        return {"tag": "BUTTON", "text": "arrow_forwardBuat"}

    async def _sleep(delay: float):
        calls.append(("sleep", delay))

    monkeypatch.setattr(session, "_click_best_candidate", _click_best_candidate)
    monkeypatch.setattr("core.videogen.flow_cdp.asyncio.sleep", _sleep)

    await session.click_generate_button()

    assert calls == [
        (
            "click_best_candidate",
            {
                "include_tokens": ("arrow_forward", "generate", "create", "submit", "send", "buat"),
                "exclude_tokens": ("add_2", "upload", "media"),
                "exact_text": None,
            },
        ),
        ("sleep", 0.3),
    ]


@pytest.mark.asyncio
async def test_verify_flow_page_accepts_matching_location(monkeypatch):
    session = FlowCDPSession("http://127.0.0.1:9446")
    session._selected_page_url = "https://labs.google/fx/id/tools/flow/project/abc"

    async def _evaluate(expression: str, **kwargs):
        return "https://labs.google/fx/id/tools/flow/project/abc"

    monkeypatch.setattr(session, "evaluate", _evaluate)

    await session._verify_flow_page()


@pytest.mark.asyncio
async def test_verify_flow_page_rejects_non_flow_location(monkeypatch):
    session = FlowCDPSession("http://127.0.0.1:9446")
    session._selected_page_url = "https://labs.google/fx/id/tools/flow/project/abc"

    async def _evaluate(expression: str, **kwargs):
        return "https://accounts.google.com/"

    monkeypatch.setattr(session, "evaluate", _evaluate)

    with pytest.raises(RuntimeError, match="Flow CDP target mismatch"):
        await session._verify_flow_page()


@pytest.mark.asyncio
async def test_submit_generation_shortcut_dispatches_control_enter(monkeypatch):
    session = FlowCDPSession("http://127.0.0.1:9446")
    calls: list[tuple[str, object]] = []

    async def _focus_prompt_input():
        calls.append(("focus", None))

    async def _send(method: str, params: dict | None = None):
        calls.append((method, params or {}))
        return {"result": {}}

    async def _sleep(delay: float):
        calls.append(("sleep", delay))

    monkeypatch.setattr(session, "_focus_prompt_input", _focus_prompt_input)
    monkeypatch.setattr(session, "send", _send)
    monkeypatch.setattr("core.videogen.flow_cdp.asyncio.sleep", _sleep)

    await session.submit_generation_shortcut()

    assert calls[0] == ("focus", None)
    assert calls[1][0] == "Input.dispatchKeyEvent"
    assert calls[2][0] == "Input.dispatchKeyEvent"
    assert calls[3][0] == "Input.dispatchKeyEvent"
    assert calls[4][0] == "Input.dispatchKeyEvent"
    assert calls[5] == ("sleep", 0.3)
