"""Lightweight raw DevTools helpers for Flow browser tabs."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import time
from typing import Any

import httpx
import websockets

_FLOW_URL_HINTS = (
    "labs.google/fx/id/tools/flow",
    "labs.google/fx/id/tools/flow/project",
)


def _normalize_cdp_base(cdp_url: str) -> str:
    return str(cdp_url or "").rstrip("/")


def _is_expected_flow_url(url: str) -> bool:
    normalized = str(url or "").strip().lower()
    return any(token in normalized for token in _FLOW_URL_HINTS)


async def find_flow_page_target(cdp_url: str) -> tuple[str, str]:
    base_url = _normalize_cdp_base(cdp_url)
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.get(f"{base_url}/json/list")
        response.raise_for_status()
        payload = response.json()

    page_candidates = [
        item
        for item in payload
        if isinstance(item, dict) and item.get("type") == "page"
    ]
    if not page_candidates:
        raise RuntimeError(f"No page targets available for Flow CDP at {cdp_url}")

    for item in page_candidates:
        url = str(item.get("url", ""))
        if _is_expected_flow_url(url):
            ws_url = str(item.get("webSocketDebuggerUrl", "")).strip()
            if ws_url:
                return ws_url, url

    ws_url = str(page_candidates[0].get("webSocketDebuggerUrl", "")).strip()
    if not ws_url:
        raise RuntimeError(f"No websocket debugger target available for Flow CDP at {cdp_url}")
    fallback_url = str(page_candidates[0].get("url", "")).strip()
    return ws_url, fallback_url


class FlowCDPSession:
    def __init__(self, cdp_url: str):
        self.cdp_url = cdp_url
        self._ws_url: str | None = None
        self._selected_page_url: str | None = None
        self._websocket = None
        self._reader_task: asyncio.Task[None] | None = None
        self._next_id = 1
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._event_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._event_backlog: list[dict[str, Any]] = []

    async def __aenter__(self) -> "FlowCDPSession":
        self._ws_url, self._selected_page_url = await find_flow_page_target(self.cdp_url)
        self._websocket = await websockets.connect(self._ws_url, max_size=None)
        self._reader_task = asyncio.create_task(self._reader_loop())
        await self.send("Runtime.enable")
        await self.send("Page.enable")
        await self._verify_flow_page()
        await self.send("Network.enable")
        await self.send("DOM.enable")
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._reader_task is not None:
            self._reader_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reader_task
        if self._websocket is not None:
            await self._websocket.close()
        for future in self._pending.values():
            if not future.done():
                future.cancel()
        self._pending.clear()

    async def _reader_loop(self) -> None:
        assert self._websocket is not None
        try:
            async for raw in self._websocket:
                data = json.loads(raw)
                message_id = data.get("id")
                if isinstance(message_id, int) and message_id in self._pending:
                    future = self._pending.pop(message_id)
                    if not future.done():
                        future.set_result(data)
                    continue
                await self._event_queue.put(data)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            for future in self._pending.values():
                if not future.done():
                    future.set_exception(exc)

    async def send(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        assert self._websocket is not None
        message_id = self._next_id
        self._next_id += 1
        payload: dict[str, Any] = {"id": message_id, "method": method}
        if params:
            payload["params"] = params
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[message_id] = future
        await self._websocket.send(json.dumps(payload))
        result = await future
        if "error" in result:
            raise RuntimeError(f"CDP {method} failed: {result['error']}")
        return result

    async def evaluate(
        self,
        expression: str,
        *,
        await_promise: bool = True,
        return_by_value: bool = True,
    ) -> Any:
        result = await self.send(
            "Runtime.evaluate",
            {
                "expression": expression,
                "awaitPromise": await_promise,
                "returnByValue": return_by_value,
            },
        )
        exception = result.get("result", {}).get("exceptionDetails")
        if exception:
            text = exception.get("text") or "Runtime.evaluate failed"
            raise RuntimeError(str(text))
        remote = result.get("result", {}).get("result", {})
        if "value" in remote:
            return remote["value"]
        return None

    async def _verify_flow_page(self) -> None:
        href = str(await self.evaluate("window.location.href")).strip()
        if _is_expected_flow_url(href):
            return

        expected = self._selected_page_url or self.cdp_url
        raise RuntimeError(
            "Flow CDP target mismatch: expected a Flow page but attached to "
            f"{href or '<empty>'} via {expected}"
        )

    async def wait_for_event(
        self,
        predicate,
        *,
        timeout_seconds: int,
    ) -> dict[str, Any] | None:
        for index, event in enumerate(list(self._event_backlog)):
            if predicate(event):
                return self._event_backlog.pop(index)

        deadline = time.monotonic() + timeout_seconds
        skipped: list[dict[str, Any]] = []
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self._event_backlog.extend(skipped)
                return None
            try:
                event = await asyncio.wait_for(self._event_queue.get(), timeout=remaining)
            except asyncio.TimeoutError:
                self._event_backlog.extend(skipped)
                return None
            if predicate(event):
                self._event_backlog.extend(skipped)
                return event
            skipped.append(event)

    @staticmethod
    def _candidate_haystack(candidate: dict[str, Any]) -> str:
        return " ".join(
            str(candidate.get(key) or "").lower()
            for key in ("text", "ariaLabel", "role", "tag")
        )

    @classmethod
    def _score_click_candidate(
        cls,
        candidate: dict[str, Any],
        *,
        include_tokens: tuple[str, ...],
        exact_text: str | None,
    ) -> int:
        haystack = cls._candidate_haystack(candidate)
        score = 0
        if exact_text and exact_text.lower() in haystack:
            score += 10
        for token in include_tokens:
            if token in haystack:
                score += 3
        tag = str(candidate.get("tag") or "").upper()
        role = str(candidate.get("role") or "").lower()
        if tag == "BUTTON":
            score += 8
        elif role in {"button", "combobox", "tab", "menuitem", "option"}:
            score += 5
        text_length = len(str(candidate.get("text") or ""))
        if text_length > 240:
            score -= 8
        elif text_length > 120:
            score -= 4
        return score

    @staticmethod
    def _body_indicates_loading(body_text: str) -> bool:
        normalized = "".join(str(body_text or "").lower().split())
        return any(token in normalized for token in ("memuat", "loading", "load"))

    async def wait_until_surface_ready(self, *, timeout_seconds: int = 15) -> str:
        deadline = time.monotonic() + timeout_seconds
        last_body = ""
        while time.monotonic() < deadline:
            body_text = await self.evaluate("document.body ? document.body.innerText.slice(0, 1200) : ''")
            last_body = str(body_text or "")
            if last_body and not self._body_indicates_loading(last_body):
                return last_body
            await asyncio.sleep(0.5)
        return last_body

    @staticmethod
    def _visible_clickables_js() -> str:
        return """
        (() => {
          const selectors = 'button,[role="button"],[role="combobox"],[role="tab"],[role="option"],[role="menuitem"],li,div';
          return Array.from(document.querySelectorAll(selectors))
            .map((node, index) => {
              const rect = node.getBoundingClientRect();
              const visible = !!(
                rect.width > 0 &&
                rect.height > 0 &&
                (node.offsetParent !== null || getComputedStyle(node).position === 'fixed')
              );
              return {
                index,
                tag: node.tagName,
                role: node.getAttribute('role'),
                text: ((node.textContent || '') + ' ' + (node.getAttribute('aria-label') || '')).trim(),
                ariaLabel: node.getAttribute('aria-label'),
                x: rect.left + (rect.width / 2),
                y: rect.top + (rect.height / 2),
                width: rect.width,
                height: rect.height,
                visible,
              };
            })
            .filter((entry) => entry.visible);
        })()
        """

    async def _get_visible_clickables(self) -> list[dict[str, Any]]:
        payload = await self.evaluate(self._visible_clickables_js())
        return payload if isinstance(payload, list) else []

    async def _trusted_click_point(self, x: float, y: float) -> None:
        await self.send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, "button": "left"})
        await self.send("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x, "y": y, "button": "left", "clickCount": 1})
        await self.send("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x, "y": y, "button": "left", "clickCount": 1})

    async def _click_best_candidate(
        self,
        *,
        include_tokens: tuple[str, ...],
        exclude_tokens: tuple[str, ...] = (),
        exact_text: str | None = None,
    ) -> dict[str, Any]:
        candidates = await self._get_visible_clickables()
        best_candidate: dict[str, Any] | None = None
        best_score = -10_000
        for candidate in candidates:
            haystack = self._candidate_haystack(candidate)
            if exact_text and exact_text.lower() not in haystack:
                continue
            if include_tokens and not any(token in haystack for token in include_tokens):
                continue
            if any(token in haystack for token in exclude_tokens):
                continue
            score = self._score_click_candidate(
                candidate,
                include_tokens=include_tokens,
                exact_text=exact_text,
            )
            if score > best_score:
                best_score = score
                best_candidate = candidate
        if not best_candidate:
            raise RuntimeError(
                f"Could not find visible Flow target for include_tokens={include_tokens} exact_text={exact_text!r}"
            )
        await self._trusted_click_point(float(best_candidate["x"]), float(best_candidate["y"]))
        await asyncio.sleep(0.35)
        return best_candidate

    async def open_project(self, project_id: str) -> None:
        current_url = await self.evaluate("location.href")
        if isinstance(current_url, str) and f"/project/{project_id}" in current_url:
            await self.wait_until_surface_ready()
            return
        await self.send(
            "Page.navigate",
            {"url": f"https://labs.google/fx/id/tools/flow/project/{project_id}"},
        )
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            current_url = await self.evaluate("location.href")
            if isinstance(current_url, str) and f"/project/{project_id}" in current_url:
                await self.wait_until_surface_ready()
                return
            await asyncio.sleep(0.5)
        raise RuntimeError(f"Timed out opening Flow project {project_id}")

    async def ensure_video_generation_surface(
        self,
        *,
        aspect_label: str,
        multiplier_label: str,
    ) -> None:
        try:
            await self._click_best_candidate(
                include_tokens=("nano banana", "veo", "crop_", "video"),
                exclude_tokens=("arrow_forward", "add_2", "buat"),
            )
        except RuntimeError:
            pass

        for label in ("video", aspect_label.lower(), multiplier_label.lower()):
            try:
                await self._click_best_candidate(
                    include_tokens=(label,),
                    exact_text=label,
                    exclude_tokens=("arrow_forward", "add_2"),
                )
            except RuntimeError:
                continue

    async def dismiss_transient_overlays(self) -> None:
        await self.send(
            "Input.dispatchKeyEvent",
            {
                "type": "rawKeyDown",
                "key": "Escape",
                "code": "Escape",
                "windowsVirtualKeyCode": 27,
                "nativeVirtualKeyCode": 27,
            },
        )
        await self.send(
            "Input.dispatchKeyEvent",
            {
                "type": "keyUp",
                "key": "Escape",
                "code": "Escape",
                "windowsVirtualKeyCode": 27,
                "nativeVirtualKeyCode": 27,
            },
        )
        await asyncio.sleep(0.2)

    async def _focus_prompt_input(self) -> None:
        payload = await self.evaluate(
            """
            (() => {
              const selectors = [
                '[role="textbox"]',
                '[contenteditable]:not([contenteditable="false"])',
                'textarea:not(.g-recaptcha-response)',
                'input[type="text"][placeholder*="prompt" i]',
                'input[type="text"][placeholder*="describe" i]',
                'input[type="text"][placeholder*="type" i]',
                'textarea[placeholder]',
              ];
              for (const selector of selectors) {
                const candidate = document.querySelector(selector);
                if (!candidate) continue;
                const rect = candidate.getBoundingClientRect();
                const visible = !!(
                  rect.width > 0 &&
                  rect.height > 0 &&
                  (candidate.offsetParent !== null || getComputedStyle(candidate).position === 'fixed')
                );
                if (!visible) continue;
                return {
                  selector,
                  x: rect.left + (rect.width / 2),
                  y: rect.top + (rect.height / 2),
                };
              }
              return null;
            })()
            """
        )
        if not isinstance(payload, dict):
            raise RuntimeError("Could not find prompt input")
        await self._trusted_click_point(float(payload["x"]), float(payload["y"]))
        await asyncio.sleep(0.2)

    async def _set_prompt_text_via_dom(self, prompt: str) -> bool:
        payload = await self.evaluate(
            f"""
            (() => {{
              const editor = document.querySelector('[role="textbox"][data-slate-editor="true"]')
                || document.querySelector('[role="textbox"]')
                || document.querySelector('[contenteditable]:not([contenteditable="false"])');
              if (!editor) return {{ ok: false, reason: 'no-editor' }};

              editor.focus();

              const selection = window.getSelection();
              const range = document.createRange();
              range.selectNodeContents(editor);
              range.collapse(false);
              selection.removeAllRanges();
              selection.addRange(range);

              const nextPrompt = {json.dumps(prompt)};
              let inserted = false;
              try {{
                inserted = document.execCommand('insertText', false, nextPrompt);
              }} catch (error) {{
                inserted = false;
              }}

              let text = String(editor.innerText || editor.textContent || '').replace(/\\uFEFF/g, '').trim();
              if (!text || text === 'Apa yang ingin Anda buat?' || text === 'Apa yang terjadi berikutnya?' || text !== nextPrompt) {{
                editor.textContent = nextPrompt;
                editor.dispatchEvent(new InputEvent('beforeinput', {{
                  bubbles: true,
                  cancelable: true,
                  inputType: 'insertText',
                  data: nextPrompt,
                }}));
                editor.dispatchEvent(new InputEvent('input', {{
                  bubbles: true,
                  inputType: 'insertText',
                  data: nextPrompt,
                }}));
                text = String(editor.innerText || editor.textContent || '').replace(/\\uFEFF/g, '').trim();
              }}

              return {{
                ok: text === nextPrompt,
                inserted,
                text,
              }};
            }})()
            """
        )
        return isinstance(payload, dict) and bool(payload.get("ok"))

    async def _read_prompt_text(self) -> str:
        payload = await self.evaluate(
            """
            (() => {
              const editor = document.querySelector('[role="textbox"][data-slate-editor="true"]')
                || document.querySelector('[role="textbox"]')
                || document.querySelector('[contenteditable]:not([contenteditable="false"])');
              if (!editor) return '';
              return String(editor.innerText || editor.textContent || '').replace(/\uFEFF/g, '').trim();
            })()
            """
        )
        return str(payload or "")

    async def set_prompt_text(self, prompt: str) -> None:
        await self._focus_prompt_input()
        await self.send("Input.insertText", {"text": prompt})
        current_text = await self._read_prompt_text()
        if current_text == prompt:
            return
        if await self._set_prompt_text_via_dom(prompt):
            return
        for char in prompt:
            key_code = 32 if char == " " else ord(char.upper())
            code = "Space" if char == " " else (f"Key{char.upper()}" if char.isalpha() else "")
            key = " " if char == " " else char
            await self.send(
                "Input.dispatchKeyEvent",
                {
                    "type": "keyDown",
                    "text": char,
                    "unmodifiedText": char,
                    "key": key,
                    "code": code,
                    "windowsVirtualKeyCode": key_code,
                    "nativeVirtualKeyCode": key_code,
                },
            )
            await self.send(
                "Input.dispatchKeyEvent",
                {
                    "type": "keyUp",
                    "key": key,
                    "code": code,
                    "windowsVirtualKeyCode": key_code,
                    "nativeVirtualKeyCode": key_code,
                },
            )
        await asyncio.sleep(0.3)

    async def click_generate_button(self) -> None:
        await self._click_best_candidate(
            include_tokens=("arrow_forward", "generate", "create", "submit", "send", "buat"),
            exclude_tokens=("add_2", "upload", "media"),
        )
        await asyncio.sleep(0.3)

    async def submit_generation_shortcut(self) -> None:
        await self._focus_prompt_input()
        await self.send(
            "Input.dispatchKeyEvent",
            {
                "type": "keyDown",
                "key": "Control",
                "code": "ControlLeft",
                "windowsVirtualKeyCode": 17,
                "nativeVirtualKeyCode": 17,
            },
        )
        await self.send(
            "Input.dispatchKeyEvent",
            {
                "type": "keyDown",
                "key": "Enter",
                "code": "Enter",
                "windowsVirtualKeyCode": 13,
                "nativeVirtualKeyCode": 13,
                "modifiers": 2,
            },
        )
        await self.send(
            "Input.dispatchKeyEvent",
            {
                "type": "keyUp",
                "key": "Enter",
                "code": "Enter",
                "windowsVirtualKeyCode": 13,
                "nativeVirtualKeyCode": 13,
                "modifiers": 2,
            },
        )
        await self.send(
            "Input.dispatchKeyEvent",
            {
                "type": "keyUp",
                "key": "Control",
                "code": "ControlLeft",
                "windowsVirtualKeyCode": 17,
                "nativeVirtualKeyCode": 17,
            },
        )
        await asyncio.sleep(0.3)

    async def wait_for_generate_response(self, *, timeout_seconds: int) -> dict[str, Any] | None:
        def _matches(event: dict[str, Any]) -> bool:
            if event.get("method") != "Network.responseReceived":
                return False
            params = event.get("params", {})
            response = params.get("response", {})
            url = str(response.get("url") or "")
            return "batchAsyncGenerateVideo" in url and int(response.get("status") or 0) == 200

        event = await self.wait_for_event(_matches, timeout_seconds=timeout_seconds)
        if not event:
            return None
        request_id = str(event.get("params", {}).get("requestId") or "").strip()
        if not request_id:
            return None
        await self.wait_for_event(
            lambda queued_event: queued_event.get("method") == "Network.loadingFinished"
            and str(queued_event.get("params", {}).get("requestId") or "").strip() == request_id,
            timeout_seconds=timeout_seconds,
        )
        body_result = await self.send("Network.getResponseBody", {"requestId": request_id})
        payload = body_result.get("result", {})
        body = payload.get("body")
        if not isinstance(body, str) or not body:
            return None
        if payload.get("base64Encoded"):
            body = base64.b64decode(body).decode("utf-8")
        return json.loads(body)


def open_flow_cdp_session(cdp_url: str) -> FlowCDPSession:
    return FlowCDPSession(cdp_url)


async def evaluate_on_flow_page(
    cdp_url: str,
    expression: str,
    *,
    await_promise: bool = True,
    return_by_value: bool = True,
) -> Any:
    async with open_flow_cdp_session(cdp_url) as session:
        return await session.evaluate(
            expression,
            await_promise=await_promise,
            return_by_value=return_by_value,
        )
