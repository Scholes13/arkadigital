r"""Google Flow API Client - Direct HTTP.

Generate videos using Google Flow (Veo 3.1) via direct API calls.

Usage:
  1) Get access token from browser:
     - Open https://labs.google/fx/id/tools/flow in Chrome CDP
     - Or provide token manually

  2) Generate video:
     .\.venv\Scripts\python.exe scripts\flow_api_client.py generate -p "A cat in space"

  3) List credits:
     .\.venv\Scripts\python.exe scripts\flow_api_client.py credits

  4) With CDP auto-token:
     .\.venv\Scripts\python.exe scripts\flow_api_client.py --cdp-url http://127.0.0.1:9444 generate -p "prompt"
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.videogen.flow_cdp import evaluate_on_flow_page, open_flow_cdp_session


class FlowAuthError(RuntimeError):
    """Raised when Flow browser/API auth state is no longer valid."""


class FlowSurfaceStateError(RuntimeError):
    """Raised when the attached Flow tab is in a non-generating UI state."""


# ── Video helpers ────────────────────────────────────────────────────

def extract_last_frame(video_path: str, output_path: str | None = None) -> str:
    """Extract the last frame from a video file using OpenCV."""
    import cv2

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video: {video_path}")

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total_frames <= 0:
        raise RuntimeError(f"Video has no frames: {video_path}")

    # Seek to last frame
    cap.set(cv2.CAP_PROP_POS_FRAMES, total_frames - 1)
    ret, frame = cap.read()
    cap.release()

    if not ret or frame is None:
        raise RuntimeError(f"Could not read last frame from: {video_path}")

    if not output_path:
        output_path = str(Path(video_path).with_suffix(".last_frame.png"))

    cv2.imwrite(output_path, frame)
    return output_path


def concat_videos(video_paths: list[str], output_path: str) -> str:
    """Concatenate multiple videos using OpenCV."""
    import cv2

    if not video_paths:
        raise RuntimeError("No videos to concatenate")

    # Get properties from first video
    cap0 = cv2.VideoCapture(video_paths[0])
    fps = cap0.get(cv2.CAP_PROP_FPS) or 30.0
    width = int(cap0.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap0.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap0.release()

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    for vpath in video_paths:
        cap = cv2.VideoCapture(vpath)
        # Resize if dimensions differ
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if frame.shape[1] != width or frame.shape[0] != height:
                frame = cv2.resize(frame, (width, height))
            writer.write(frame)
        cap.release()

    writer.release()
    return output_path


API_BASE = "https://aisandbox-pa.googleapis.com/v1"
TRPC_BASE = "https://labs.google/fx/api/trpc"
API_KEY = "AIzaSyBtrm0o5ab1c-Ec8ZuLcGt3oJAA5VWt3pY"

ASPECT_RATIOS = {
    "landscape": "VIDEO_ASPECT_RATIO_LANDSCAPE",
    "portrait": "VIDEO_ASPECT_RATIO_PORTRAIT",
    "square": "VIDEO_ASPECT_RATIO_SQUARE",
    "16:9": "VIDEO_ASPECT_RATIO_LANDSCAPE",
    "9:16": "VIDEO_ASPECT_RATIO_PORTRAIT",
    "1:1": "VIDEO_ASPECT_RATIO_SQUARE",
}

MODELS = {
    "veo3.1": "veo_3_1_t2v_fast",
    "veo3.1-fast": "veo_3_1_t2v_fast",
}


class FlowAPIClient:
    def __init__(self, access_token: str, cdp_url: str | None = None):
        self.access_token = access_token
        self._cdp_url = cdp_url
        self.client = httpx.AsyncClient(
            timeout=120,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/146.0.0.0 Safari/537.36"
                ),
                "Referer": "https://labs.google/",
                "Origin": "https://labs.google",
            },
        )

    async def close(self):
        await self.client.aclose()

    @staticmethod
    def _preferred_generate_button_tokens() -> tuple[str, ...]:
        return (
            "arrow_forward",
            "generate",
            "create",
            "submit",
            "send",
            "buat",
        )

    @staticmethod
    def _flow_aspect_label(aspect: str) -> str:
        mapping = {
            "VIDEO_ASPECT_RATIO_PORTRAIT": "9:16",
            "VIDEO_ASPECT_RATIO_LANDSCAPE": "16:9",
            "VIDEO_ASPECT_RATIO_SQUARE": "1:1",
        }
        return mapping.get(str(aspect or "").upper(), "16:9")

    @staticmethod
    def _excluded_generate_button_tokens() -> tuple[str, ...]:
        return (
            "add_2",
            "add",
            "media",
            "scenebuilder",
            "upload",
        )

    @classmethod
    def _score_generate_button_candidate(cls, candidate: dict[str, Any]) -> int:
        if not isinstance(candidate, dict):
            return -1
        if bool(candidate.get("disabled")):
            return -1
        haystack = " ".join(
            str(candidate.get(key) or "").lower()
            for key in ("text", "ariaLabel", "testId")
        )
        score = 0
        for token in cls._preferred_generate_button_tokens():
            if token in haystack:
                score += 3
        for token in cls._excluded_generate_button_tokens():
            if token in haystack:
                score -= 5
        if "arrow_forward" in haystack:
            score += 6
        if any(token in haystack for token in ("generate", "buat", "create", "submit", "send")):
            score += 2
        return score

    @classmethod
    def _page_surface_ready_for_video_generation(
        cls,
        elements: list[dict[str, Any]],
    ) -> bool:
        has_visible_textbox = False
        has_visible_submit = False
        has_video_surface_control = False
        has_image_surface_control = False
        has_start_frame_slot = False
        has_end_frame_slot = False
        for element in elements:
            if not isinstance(element, dict) or not bool(element.get("visible")):
                continue
            role = str(element.get("role") or "").lower()
            content_editable = str(element.get("contentEditable") or "").lower()
            tag = str(element.get("tag") or "").upper()
            text_haystack = " ".join(
                str(element.get(key) or "").lower()
                for key in ("text", "ariaLabel", "testId")
            )
            if role == "textbox" or (
                tag in {"DIV", "SPAN", "P"} and content_editable not in {"", "false", "inherit"}
            ):
                has_visible_textbox = True
            if tag == "BUTTON" and cls._score_generate_button_candidate(element) > 0:
                has_visible_submit = True
            if any(token in text_haystack for token in ("mulai", "start frame", "start image")):
                has_start_frame_slot = True
            if any(token in text_haystack for token in ("akhir", "end frame", "end image")):
                has_end_frame_slot = True
            if (
                "video" in text_haystack
                and any(token in text_haystack for token in ("9:16", "16:9", "1:1", "3:4", "x1", "crop_"))
            ):
                has_video_surface_control = True
            if any(token in text_haystack for token in ("nano banana", "gambar", "image", "x2", "x3", "x4")):
                has_image_surface_control = True
        if not (has_visible_textbox and has_visible_submit):
            return False
        if has_video_surface_control or (has_start_frame_slot and has_end_frame_slot):
            return True
        return not has_image_surface_control

    @classmethod
    def _should_wait_for_generation_surface(
        cls,
        body_excerpt: str,
        elements: list[dict[str, Any]],
    ) -> bool:
        if cls._page_surface_ready_for_video_generation(elements):
            return False
        lowered = "".join(str(body_excerpt or "").lower().split())
        return any(token in lowered for token in ("memuat", "loading", "load"))

    @staticmethod
    def _response_log_indicates_image_generation(
        response_log: list[dict[str, Any]],
    ) -> bool:
        for entry in response_log:
            url = str(entry.get("url") or "").lower()
            if "batchgenerateimages" in url:
                return True
        return False

    @classmethod
    def _button_selection_js(cls) -> str:
        preferred_tokens = json.dumps(list(cls._preferred_generate_button_tokens()))
        excluded_tokens = json.dumps(list(cls._excluded_generate_button_tokens()))
        return f"""
        const preferredTokens = {preferred_tokens};
        const excludedTokens = {excluded_tokens};
        const buttons = Array.from(document.querySelectorAll('button'));
        const scoredButtons = buttons
          .map((candidate) => {{
            if (!candidate || candidate.disabled) return {{ candidate, score: -1 }};
            const visible = candidate.offsetParent !== null || getComputedStyle(candidate).position === 'fixed';
            if (!visible) return {{ candidate, score: -1 }};
            const text = ((candidate.textContent || '') + ' ' + (candidate.getAttribute('aria-label') || '')).toLowerCase();
            const testId = (candidate.getAttribute('data-testid') || '').toLowerCase();
            const haystack = `${{text}} ${{testId}}`;
            let score = 0;
            for (const token of preferredTokens) {{
              if (haystack.includes(token)) score += 3;
            }}
            for (const token of excludedTokens) {{
              if (haystack.includes(token)) score -= 5;
            }}
            if (haystack.includes('arrow_forward')) score += 6;
            if (haystack.includes('generate') || haystack.includes('buat') || haystack.includes('create')) score += 2;
            return {{ candidate, score }};
          }})
          .filter((entry) => entry.score > 0)
          .sort((left, right) => right.score - left.score);
        const generateButton = scoredButtons.length ? scoredButtons[0].candidate : null;
        """

    @classmethod
    def _network_capture_js(cls) -> str:
        return """
        let captured = null;
        const requestLog = [];
        const originalFetch = window.fetch.bind(window);
        const OriginalXHR = window.XMLHttpRequest;
        const captureResponsePayload = async (url, response) => {
          try {
            requestLog.push({ transport: 'fetch', url: String(url || ''), status: response?.status || null });
            if (!String(url || '').includes('batchAsyncGenerateVideo')) return;
            if (response && typeof response.clone === 'function') {
              const clone = response.clone();
              const payload = await clone.json();
              if (payload) captured = payload;
            }
          } catch (error) {}
        };
        class LoggedXHR extends OriginalXHR {
          open(method, url, ...rest) {
            this.__arka_url = url;
            return super.open(method, url, ...rest);
          }
          send(body) {
            this.addEventListener('loadend', () => {
              try {
                requestLog.push({ transport: 'xhr', url: String(this.__arka_url || ''), status: this.status });
                if (
                  String(this.__arka_url || '').includes('batchAsyncGenerateVideo') &&
                  this.status === 200 &&
                  this.responseText
                ) {
                  const payload = JSON.parse(this.responseText);
                  if (payload) captured = payload;
                }
              } catch (error) {}
            });
            return super.send(body);
          }
        }
        window.fetch = async (...args) => {
          const response = await originalFetch(...args);
          const url = typeof args[0] === 'string' ? args[0] : (args[0]?.url || '');
          await captureResponsePayload(url, response);
          return response;
        };
        window.XMLHttpRequest = LoggedXHR;
        """

    @staticmethod
    def _network_capture_restore_js() -> str:
        return """
        window.fetch = originalFetch;
        window.XMLHttpRequest = OriginalXHR;
        """

    @staticmethod
    def _prompt_input_js(prompt_json: str) -> str:
        return f"""
        promptInput.focus();
        if (promptInput.isContentEditable || promptInput.getAttribute('role') === 'textbox') {{
          promptInput.textContent = '';
          try {{
            const selection = window.getSelection();
            if (selection) {{
              const range = document.createRange();
              range.selectNodeContents(promptInput);
              range.collapse(false);
              selection.removeAllRanges();
              selection.addRange(range);
            }}
            document.execCommand('insertText', false, {prompt_json});
          }} catch (error) {{}}
          if ((promptInput.textContent || '').trim() !== {prompt_json}.trim()) {{
            promptInput.textContent = {prompt_json};
          }}
          promptInput.dispatchEvent(new InputEvent('beforeinput', {{ bubbles: true, data: {prompt_json}, inputType: 'insertText' }}));
          promptInput.dispatchEvent(new InputEvent('input', {{ bubbles: true, data: {prompt_json}, inputType: 'insertText' }}));
        }} else {{
          const prototype = Object.getPrototypeOf(promptInput);
          const descriptor = prototype ? Object.getOwnPropertyDescriptor(prototype, 'value') : null;
          if (descriptor && descriptor.set) {{
            descriptor.set.call(promptInput, {prompt_json});
          }} else {{
            promptInput.value = {prompt_json};
          }}
          promptInput.dispatchEvent(new InputEvent('input', {{ bubbles: true, data: {prompt_json}, inputType: 'insertText' }}));
        }}
        promptInput.dispatchEvent(new Event('change', {{ bubbles: true }}));
        """

    @staticmethod
    def _mode_selection_js() -> str:
        return """
        const findVisibleTextCandidate = (selectors, matcher) => {
          const nodes = Array.from(document.querySelectorAll(selectors));
          return nodes.find((node) => {
            if (!node) return false;
            const visible = node.offsetParent !== null || getComputedStyle(node).position === 'fixed';
            if (!visible) return false;
            const text = ((node.textContent || '') + ' ' + (node.getAttribute('aria-label') || '')).trim();
            return matcher(text.toLowerCase());
          }) || null;
        };

        const currentMode = findVisibleTextCandidate('button,[role="button"],[role="combobox"]', (text) => (
          text.includes('nano banana') ||
          text.includes('crop_16_9') ||
          text.includes('video')
        ));
        if (currentMode) {
          const currentText = ((currentMode.textContent || '') + ' ' + (currentMode.getAttribute('aria-label') || '')).toLowerCase();
          if (!currentText.includes('videocrop_16_9x1')) {
            currentMode.click();
            await sleep(500);
            const videoModeOption = findVisibleTextCandidate(
              'button,[role="button"],[role="option"],[role="menuitem"],li,div',
              (text) => text.includes('videocrop_16_9x1') || text.includes('video crop_16_9x1') || text.includes('video')
            );
            if (videoModeOption) {
              videoModeOption.click();
              await sleep(1000);
            }
          }
        }
        """

    @staticmethod
    def _surface_snapshot_js() -> str:
        return """
        (() => {
          const selectors = '[role="textbox"], [contenteditable], button, [role="button"], [role="combobox"]';
          return Array.from(document.querySelectorAll(selectors)).map((node, index) => ({
            index,
            tag: node.tagName,
            role: node.getAttribute('role'),
            text: ((node.textContent || '') + ' ' + (node.getAttribute('aria-label') || '')).trim(),
            ariaLabel: node.getAttribute('aria-label'),
            testId: node.getAttribute('data-testid'),
            disabled: !!node.disabled,
            visible: !!(node.offsetParent !== null || getComputedStyle(node).position === 'fixed'),
            contentEditable: node.getAttribute('contenteditable'),
          }));
        })()
        """

    @classmethod
    def _build_text_to_video_expression(cls, *, prompt: str, project_id: str) -> str:
        prompt_json = json.dumps(prompt)
        project_id_json = json.dumps(project_id)
        return f"""
        (async () => {{
          const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
          const projectId = {project_id_json};
          const projectUrl = `https://labs.google/fx/id/tools/flow/project/${{projectId}}`;
          if (!location.href.includes(`/project/${{projectId}}`)) {{
            location.href = projectUrl;
            for (let i = 0; i < 60; i++) {{
              if (location.href.includes(`/project/${{projectId}}`)) break;
              await sleep(500);
            }}
            await sleep(3000);
          }}

          {cls._network_capture_js()}

          try {{
            const inputSelectors = [
              'textarea:not(.g-recaptcha-response)',
              '[contenteditable="true"]',
              'input[type="text"][placeholder*="prompt" i]',
              'input[type="text"][placeholder*="describe" i]',
              'input[type="text"][placeholder*="type" i]',
              '[role="textbox"]',
              'textarea[placeholder]',
            ];
            let promptInput = null;
            for (const selector of inputSelectors) {{
              const candidate = document.querySelector(selector);
              if (candidate && (candidate.offsetParent !== null || getComputedStyle(candidate).position === 'fixed')) {{
                promptInput = candidate;
                break;
              }}
            }}
            if (!promptInput) {{
              return {{ error: 'Could not find prompt input' }};
            }}

            {cls._mode_selection_js()}
            {cls._prompt_input_js(prompt_json)}
            await sleep(500);

            {cls._button_selection_js()}
            if (!generateButton) {{
              return {{
                error: 'Could not find generate button',
                debug: {{
                  requestLog: requestLog.slice(-20),
                  bodyExcerpt: document.body.innerText.slice(0, 600),
                }},
              }};
            }}

            const selectedButtonText = ((generateButton.textContent || '') + ' ' + (generateButton.getAttribute('aria-label') || '')).trim();
            generateButton.click();
            for (let i = 0; i < 45; i++) {{
              if (captured) break;
              await sleep(1000);
            }}
            return captured || {{
              error: 'Generate request not captured. Check browser.',
              debug: {{
                selectedButtonText,
                requestLog: requestLog.slice(-20),
                bodyExcerpt: document.body.innerText.slice(0, 600),
              }},
            }};
          }} finally {{
            {cls._network_capture_restore_js()}
          }}
        }})()
        """

    @classmethod
    def _build_image_to_video_expression(
        cls,
        *,
        prompt: str,
        project_id: str,
        image_bytes_b64: str,
    ) -> str:
        prompt_json = json.dumps(prompt)
        project_id_json = json.dumps(project_id)
        image_b64_json = json.dumps(image_bytes_b64)
        return f"""
        (async () => {{
          const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
          const projectId = {project_id_json};
          const projectUrl = `https://labs.google/fx/id/tools/flow/project/${{projectId}}`;
          if (!location.href.includes(`/project/${{projectId}}`)) {{
            location.href = projectUrl;
            for (let i = 0; i < 60; i++) {{
              if (location.href.includes(`/project/${{projectId}}`)) break;
              await sleep(500);
            }}
            await sleep(3000);
          }}

          {cls._network_capture_js()}

          try {{
            const fileInput = document.querySelector('input[type="file"]');
            if (!fileInput) {{
              return {{ error: 'Could not find file input' }};
            }}

            const binary = atob({image_b64_json});
            const bytes = new Uint8Array(binary.length);
            for (let i = 0; i < binary.length; i++) {{
              bytes[i] = binary.charCodeAt(i);
            }}
            const blob = new Blob([bytes], {{ type: 'image/png' }});
            const file = new File([blob], 'start-frame.png', {{ type: 'image/png' }});
            const dataTransfer = new DataTransfer();
            dataTransfer.items.add(file);
            fileInput.files = dataTransfer.files;
            fileInput.dispatchEvent(new Event('change', {{ bubbles: true }}));
            await sleep(3000);

            const textboxes = Array.from(document.querySelectorAll('textarea, [contenteditable="true"], [role="textbox"], input[type="text"]'));
            const promptInput = textboxes.find((candidate) => candidate && (candidate.offsetParent !== null || getComputedStyle(candidate).position === 'fixed'));
            if (!promptInput) {{
              return {{ error: 'Could not find prompt input' }};
            }}

            {cls._mode_selection_js()}
            {cls._prompt_input_js(prompt_json)}
            await sleep(500);

            {cls._button_selection_js()}
            if (!generateButton) {{
              return {{
                error: 'Could not find generate button',
                debug: {{
                  requestLog: requestLog.slice(-20),
                  bodyExcerpt: document.body.innerText.slice(0, 600),
                }},
              }};
            }}

            const selectedButtonText = ((generateButton.textContent || '') + ' ' + (generateButton.getAttribute('aria-label') || '')).trim();
            generateButton.click();
            for (let i = 0; i < 45; i++) {{
              if (captured) break;
              await sleep(1000);
            }}
            return captured || {{
              error: 'Generate request not captured',
              debug: {{
                selectedButtonText,
                requestLog: requestLog.slice(-20),
                bodyExcerpt: document.body.innerText.slice(0, 600),
              }},
            }};
          }} finally {{
            {cls._network_capture_restore_js()}
          }}
        }})()
        """

    # ── Auth ─────────────────────────────────────────────────────────

    @staticmethod
    async def get_token_from_cdp(cdp_url: str) -> str:
        """Extract access token from Flow browser session via CDP."""
        last_auth_error: str | None = None
        try:
            return await FlowAPIClient._get_token_from_cdp_raw(cdp_url)
        except Exception:
            return await FlowAPIClient._get_token_from_cdp_playwright(cdp_url)

    @staticmethod
    async def _get_token_from_cdp_playwright(cdp_url: str) -> str:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(cdp_url)
            ctx = browser.contexts[0]
            new_page = await ctx.new_page()
            try:
                await new_page.goto(
                    "https://labs.google/fx/api/auth/session",
                    wait_until="domcontentloaded",
                    timeout=15000,
                )
                body = await new_page.evaluate("() => document.body.innerText")
                data = json.loads(body)
                token = data.get("access_token", "")
                if not token:
                    raise RuntimeError(f"No access_token in session: {list(data.keys())}")
                return token
            finally:
                await new_page.close()
                await browser.close()

    @staticmethod
    async def _get_token_from_cdp_raw(cdp_url: str) -> str:
        payload = await evaluate_on_flow_page(
            cdp_url,
            """
            (async () => {
              const response = await fetch('/fx/api/auth/session', { credentials: 'include' });
              return await response.json();
            })()
            """,
        )
        if not isinstance(payload, dict):
            raise RuntimeError("Flow auth session payload was not a JSON object")
        token = str(payload.get("access_token", "") or "")
        if not token:
            raise RuntimeError(f"No access_token in session: {list(payload.keys())}")
        return token

    # ── Credits ──────────────────────────────────────────────────────

    async def get_credits(self) -> dict:
        resp = await self.client.get(f"{API_BASE}/credits?key={API_KEY}")
        resp.raise_for_status()
        return resp.json()

    # ── Project Management ───────────────────────────────────────────

    async def create_project(self, title: str | None = None) -> str:
        """Create project via TRPC and prefer the active browser project on auth fallback."""
        if not title:
            from datetime import datetime
            title = datetime.now().strftime("%b %d - %H:%M")

        last_auth_error: str | None = None
        try:
            resp = await self.client.post(
                f"{TRPC_BASE}/project.createProject",
                json={"json": {"projectTitle": title, "toolName": "PINHOLE"}},
            )
            resp.raise_for_status()
            data = resp.json()
            project_id = data["result"]["data"]["json"]["result"]["projectId"]
            return project_id
        except Exception as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code in {401, 403}:
                last_auth_error = f"Flow project.createProject returned HTTP {status_code}"

        if self._cdp_url:
            project_id = await self._create_project_via_cdp(title)
            if project_id:
                return project_id

            current_project_id = await self._get_current_project_id_from_cdp()
            if current_project_id:
                body_excerpt = await self._get_current_body_excerpt_from_cdp()
                if self._body_indicates_scene_builder(body_excerpt):
                    raise FlowSurfaceStateError(
                        "Attached Flow tab is in SceneBuilder/media mode. Open a fresh text-to-video "
                        "project in the browser profile and retry."
                    )
                print(f"  Reusing current Flow project: {current_project_id}")
                return current_project_id

        if last_auth_error:
            raise FlowAuthError(
                f"{last_auth_error}. Re-login Flow in the attached browser profile and retry."
            )

        project_id = str(uuid.uuid4())
        print(f"  Using generated project ID: {project_id}")
        return project_id

    async def _create_project_via_cdp(self, title: str) -> str:
        """Create project via browser CDP."""
        try:
            result = await self._create_project_via_cdp_raw(title)
        except Exception:
            result = await self._create_project_via_cdp_playwright(title)

        if result:
            return result
        return ""

    async def _get_current_project_id_from_cdp(self) -> str | None:
        if not self._cdp_url:
            return None

        payload = await evaluate_on_flow_page(
            self._cdp_url,
            """
            (() => {
              const href = String(window.location.href || '');
              const match = href.match(/\\/project\\/([0-9a-fA-F-]+)/);
              return match ? match[1] : null;
            })()
            """,
        )
        project_id = str(payload or "").strip()
        return project_id or None

    async def _get_current_body_excerpt_from_cdp(self) -> str:
        if not self._cdp_url:
            return ""
        payload = await evaluate_on_flow_page(
            self._cdp_url,
            "document.body ? document.body.innerText.slice(0, 2000) : ''",
        )
        return str(payload or "")

    @staticmethod
    def _body_indicates_scene_builder(body_excerpt: str) -> bool:
        normalized = " ".join(str(body_excerpt or "").lower().split())
        return (
            "mulai berkreasi atau lepaskan media" in normalized
            and "mulai" in normalized
            and "akhir" in normalized
        )

    async def _create_project_via_cdp_playwright(self, title: str) -> str | None:
        """Create project via browser CDP using Playwright."""
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(self._cdp_url)
            ctx = browser.contexts[0]
            page = None
            for pg in ctx.pages:
                if "labs.google" in pg.url or "flow" in pg.url:
                    page = pg
                    break
            if not page:
                page = ctx.pages[0]

            result = await page.evaluate("""
                async (title) => {
                    try {
                        const resp = await fetch('/fx/api/trpc/project.createProject', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json' },
                            credentials: 'include',
                            body: JSON.stringify({ json: { projectTitle: title, toolName: 'PINHOLE' } })
                        });
                        const data = await resp.json();
                        return data.result.data.json.result.projectId;
                    } catch(e) {
                        return null;
                    }
                }
            """, title)

            await browser.close()

            return result

    async def _create_project_via_cdp_raw(self, title: str) -> str | None:
        payload = await evaluate_on_flow_page(
            self._cdp_url,
            f"""
            (async () => {{
              try {{
                const resp = await fetch('/fx/api/trpc/project.createProject', {{
                  method: 'POST',
                  headers: {{ 'Content-Type': 'application/json' }},
                  credentials: 'include',
                  body: JSON.stringify({{ json: {{ projectTitle: {json.dumps(title)}, toolName: 'PINHOLE' }} }})
                }});
                const data = await resp.json();
                return data?.result?.data?.json?.result?.projectId || null;
              }} catch (error) {{
                return null;
              }}
            }})()
            """,
        )
        return str(payload).strip() or None

    # ── Text to Video ────────────────────────────────────────────────

    async def generate_text_to_video(
        self,
        prompt: str,
        project_id: str,
        aspect_ratio: str = "landscape",
        model: str = "veo3.1",
        seed: int | None = None,
    ) -> dict:
        """Generate video from text prompt.

        Uses CDP browser context to execute the request because the
        googleapis endpoint requires a reCAPTCHA token that can only
        be obtained from the frontend JavaScript.
        """
        if seed is None:
            import random
            seed = random.randint(1000, 9999)

        aspect = ASPECT_RATIOS.get(aspect_ratio, "VIDEO_ASPECT_RATIO_LANDSCAPE")
        model_key = MODELS.get(model, "veo_3_1_t2v_fast")
        batch_id = str(uuid.uuid4())
        session_id = f";{int(time.time() * 1000)}"

        # Try CDP-proxied first (handles recaptcha)
        if self._cdp_url:
            return await self._generate_via_cdp(
                prompt, project_id, aspect, model_key, batch_id, session_id, seed
            )

        # Direct HTTP fallback (will fail without recaptcha)
        payload = {
            "mediaGenerationContext": {"batchId": batch_id},
            "clientContext": {
                "projectId": project_id,
                "tool": "PINHOLE",
                "userPaygateTier": "PAYGATE_TIER_ONE",
                "sessionId": session_id,
            },
            "requests": [
                {
                    "aspectRatio": aspect,
                    "seed": seed,
                    "textInput": {
                        "structuredPrompt": {"parts": [{"text": prompt}]},
                    },
                    "videoModelKey": model_key,
                    "metadata": {},
                },
            ],
            "useV2ModelConfig": True,
        }

        resp = await self.client.post(
            f"{API_BASE}/video:batchAsyncGenerateVideoText",
            json=payload,
        )

        if resp.status_code != 200:
            print(f"  HTTP {resp.status_code}: {resp.text[:300]}")
            return {"error": resp.text}

        return resp.json()

    async def _generate_via_cdp(
        self,
        prompt: str,
        project_id: str,
        aspect: str,
        model_key: str,
        batch_id: str,
        session_id: str,
        seed: int,
    ) -> dict:
        try:
            playwright_result = await self._generate_via_cdp_playwright(
                prompt, project_id, aspect, model_key, batch_id, session_id, seed
            )
            if isinstance(playwright_result, dict) and str(playwright_result.get("error", "")).strip():
                error_text = str(playwright_result.get("error", "")).lower()
                if (
                    "generate request not captured" in error_text
                    or "could not find" in error_text
                    or "image mode" in error_text
                ):
                    return await self._generate_via_cdp_raw(
                        prompt, project_id, aspect, model_key, batch_id, session_id, seed
                    )
            return playwright_result
        except Exception:
            return await self._generate_via_cdp_raw(
                prompt, project_id, aspect, model_key, batch_id, session_id, seed
            )

    async def _generate_via_cdp_playwright(
        self,
        prompt: str,
        project_id: str,
        aspect: str,
        model_key: str,
        batch_id: str,
        session_id: str,
        seed: int,
    ) -> dict:
        """Execute generate by driving the Flow UI via browser CDP.

        Fills the prompt textarea, clicks generate, and intercepts the
        API response. This lets the frontend handle recaptcha natively.
        """
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(self._cdp_url)
            ctx = browser.contexts[0]
            page = None
            for pg in ctx.pages:
                if "labs.google" in pg.url or "flow" in pg.url:
                    page = pg
                    break
            if not page:
                await browser.close()
                return {"error": "No Flow tab found in browser"}

            aspect_label = self._flow_aspect_label(aspect)
            multiplier_label = "x1"

            async def _first_visible_locator(candidates):
                for locator in candidates:
                    try:
                        if await locator.count() and await locator.first.is_visible(timeout=1000):
                            return locator.first
                    except Exception:
                        continue
                return None

            async def _click_first_visible(candidates, *, force: bool = False) -> bool:
                locator = await _first_visible_locator(candidates)
                if locator is None:
                    return False
                await locator.click(timeout=10000, force=force)
                return True

            # Navigate to project if needed
            if f"/project/{project_id}" not in page.url:
                await page.goto(
                    f"https://labs.google/fx/id/tools/flow/project/{project_id}",
                    wait_until="domcontentloaded",
                    timeout=30000,
                )
                await page.wait_for_timeout(3000)

            # Keep a short rolling response log for debugging, but use
            # expect_response for the actual generate payload because it is
            # more reliable than relying on an async event handler alone.
            result_holder = {"data": None}
            response_log: list[dict[str, Any]] = []

            def on_response(response):
                try:
                    response_log.append({"url": response.url, "status": response.status})
                    if len(response_log) > 20:
                        del response_log[:-20]
                except Exception:
                    pass

            page.on("response", on_response)

            try:
                surface_snapshot = await page.evaluate(self._surface_snapshot_js())
                body_excerpt = await page.evaluate(
                    "() => document.body ? document.body.innerText.slice(0, 800) : ''"
                )
                for _ in range(20):
                    if self._page_surface_ready_for_video_generation(surface_snapshot):
                        break
                    if not self._should_wait_for_generation_surface(
                        body_excerpt,
                        surface_snapshot,
                    ):
                        break
                    await page.wait_for_timeout(1000)
                    surface_snapshot = await page.evaluate(self._surface_snapshot_js())
                    body_excerpt = await page.evaluate(
                        "() => document.body ? document.body.innerText.slice(0, 800) : ''"
                    )
                surface_ready = self._page_surface_ready_for_video_generation(surface_snapshot)

                # Only try to force a mode switch when the current page does not
                # already expose a visible prompt surface plus a real submit button.
                if not surface_ready:
                    try:
                        mode_toggle = await _first_visible_locator(
                            [
                                page.locator("button").filter(has_text=re.compile(r"Nano Banana", re.I)),
                                page.locator("button").filter(has_text=re.compile(r"\\bVideo\\b", re.I)),
                                page.locator('[role="button"]').filter(has_text=re.compile(r"Nano Banana|\\bVideo\\b", re.I)),
                                page.locator('[role="combobox"]'),
                            ]
                        )
                        if mode_toggle is not None:
                            await mode_toggle.click(timeout=10000, force=True)
                            await page.wait_for_timeout(500)
                            await _click_first_visible(
                                [
                                    page.locator('button,[role="option"],[role="menuitem"]').filter(
                                        has_text=re.compile(r"\\bVideo\\b", re.I)
                                    )
                                ],
                                force=True,
                            )
                            await page.wait_for_timeout(500)
                            await _click_first_visible(
                                [
                                    page.locator('button,[role="option"],[role="menuitem"]').filter(
                                        has_text=aspect_label
                                    )
                                ],
                                force=True,
                            )
                            await page.wait_for_timeout(300)
                            await _click_first_visible(
                                [
                                    page.locator('button,[role="option"],[role="menuitem"]').filter(
                                        has_text=multiplier_label
                                    )
                                ],
                                force=True,
                            )
                            await page.wait_for_timeout(500)
                    except Exception:
                        pass
                    try:
                        await page.keyboard.press("Escape")
                        await page.wait_for_timeout(300)
                    except Exception:
                        pass

                # Find and fill the prompt input
                # Flow uses various input types - try multiple selectors
                prompt_input = None
                for selector in [
                    '[role="textbox"]',
                    '[contenteditable]:not([contenteditable="false"])',
                    'textarea:not(.g-recaptcha-response)',
                    'input[type="text"][placeholder*="prompt" i]',
                    'input[type="text"][placeholder*="describe" i]',
                    'input[type="text"][placeholder*="type" i]',
                    'textarea[placeholder]',
                ]:
                    try:
                        loc = page.locator(selector).first
                        if await loc.is_visible(timeout=2000):
                            prompt_input = loc
                            print(f"  Found prompt input: {selector}")
                            break
                    except Exception:
                        continue

                if not prompt_input:
                    # Debug: dump what inputs exist on the page
                    debug_info = await page.evaluate("""
                        () => {
                            const inputs = [];
                            document.querySelectorAll('textarea, input[type="text"], [contenteditable], [role="textbox"]').forEach(el => {
                                inputs.push({
                                    tag: el.tagName,
                                    type: el.type || '',
                                    placeholder: el.placeholder || '',
                                    className: (el.className || '').substring(0, 80),
                                    visible: el.offsetParent !== null || getComputedStyle(el).position === 'fixed',
                                    contentEditable: el.getAttribute('contenteditable'),
                                    role: el.getAttribute('role'),
                                    text: (el.textContent || '').trim().substring(0, 120),
                                });
                            });
                            return {
                                inputs,
                                bodyExcerpt: document.body ? document.body.innerText.slice(0, 800) : '',
                            };
                        }
                    """)
                    print(f"  Could not find prompt input. Available inputs:")
                    for inp in debug_info.get("inputs", []):
                        print(f"    {json.dumps(inp)}")
                    print(f"  Body excerpt: {debug_info.get('bodyExcerpt', '')}")
                    page.remove_listener("response", on_response)
                    await browser.close()
                    return {"error": "Could not find prompt input"}

                await prompt_input.click(force=True)
                try:
                    await page.keyboard.press("Control+A")
                except Exception:
                    pass
                await page.keyboard.type(prompt, delay=12)
                await page.wait_for_timeout(500)
                try:
                    await page.wait_for_function(
                        """
                        (expectedPrompt) => {
                          const body = document.body ? document.body.innerText : '';
                          return body.includes(expectedPrompt) && body.toLowerCase().includes('hapus perintah');
                        }
                        """,
                        prompt,
                        timeout=5000,
                    )
                except Exception:
                    try:
                        await page.wait_for_function(
                            """
                            (expectedPrompt) => {
                              const body = document.body ? document.body.innerText : '';
                              return body.includes(expectedPrompt);
                            }
                            """,
                            prompt,
                            timeout=2000,
                        )
                    except Exception:
                        pass
                body_excerpt = await page.evaluate(
                    "() => document.body ? document.body.innerText.slice(0, 800) : ''"
                )

                # Find and click the generate/create button
                generate_btn = None
                preferred_generate_btn = None
                try:
                    preferred_candidates = page.locator("button").filter(
                        has_text=re.compile(r"arrow_forward|buat|generate|create|submit|send", re.I)
                    )
                    visible_candidates = []
                    for index in range(await preferred_candidates.count()):
                        candidate = preferred_candidates.nth(index)
                        try:
                            if await candidate.is_visible(timeout=1000):
                                visible_candidates.append(candidate)
                        except Exception:
                            continue
                    if visible_candidates:
                        preferred_generate_btn = visible_candidates[-1]
                except Exception:
                    preferred_generate_btn = None

                buttons_info = await page.evaluate("""
                    () => {
                        const buttons = [];
                        document.querySelectorAll('button').forEach((b, index) => {
                            buttons.push({
                                index,
                                text: (b.textContent || '').trim().substring(0, 80),
                                ariaLabel: b.getAttribute('aria-label'),
                                type: b.type,
                                disabled: !!b.disabled,
                                visible: b.offsetParent !== null || getComputedStyle(b).position === 'fixed',
                                className: (b.className || '').substring(0, 80),
                                testId: b.getAttribute('data-testid'),
                            });
                        });
                        return buttons;
                    }
                """)
                best_button = None
                best_score = -1
                for candidate in buttons_info:
                    if not bool(candidate.get("visible")):
                        continue
                    score = self._score_generate_button_candidate(candidate)
                    if score > best_score:
                        best_score = score
                        best_button = candidate

                if preferred_generate_btn is not None:
                    generate_btn = preferred_generate_btn
                    print("  Found button:", json.dumps({"locator": "preferred-visible-submit"}))
                elif best_button and best_score > 0:
                    generate_btn = page.locator("button").nth(int(best_button["index"]))
                    print(
                        "  Found button:",
                        json.dumps(
                            {
                                "index": best_button["index"],
                                "text": best_button.get("text"),
                                "ariaLabel": best_button.get("ariaLabel"),
                                "score": best_score,
                            }
                        ),
                    )

                if not generate_btn:
                    print("  Generate button not visible; trying keyboard submit fallback")
                    try:
                        async with page.expect_response(
                            lambda response: "batchAsyncGenerateVideo" in response.url and response.status == 200,
                            timeout=12000,
                        ) as response_info:
                            await prompt_input.press("Control+Enter")
                        response = await response_info.value
                        result_holder["data"] = await response.json()
                    except Exception:
                        if self._body_indicates_scene_builder(body_excerpt):
                            page.remove_listener("response", on_response)
                            await browser.close()
                            return {
                                "error": (
                                    "Flow surface is in SceneBuilder/media mode. Open a fresh text-to-video "
                                    "project in the browser profile and retry."
                                )
                            }
                        print(f"  Could not find generate button. Visible buttons:")
                        for btn_info in buttons_info:
                            if btn_info.get("visible"):
                                print(f"    {json.dumps(btn_info)}")
                        page.remove_listener("response", on_response)
                        await browser.close()
                        return {"error": "Could not find generate button"}

                try:
                    async with page.expect_response(
                        lambda response: "batchAsyncGenerateVideo" in response.url and response.status == 200,
                        timeout=30000,
                    ) as response_info:
                        await generate_btn.click()
                        print("  Clicked generate button")
                    response = await response_info.value
                    result_holder["data"] = await response.json()
                except Exception:
                    await page.wait_for_timeout(1000)

            finally:
                page.remove_listener("response", on_response)

                await browser.close()

        if result_holder["data"]:
            return result_holder["data"]

        if self._response_log_indicates_image_generation(response_log):
            return {
                "error": "Flow surface stayed in image mode.",
                "debug": {
                    "responses": response_log,
                    "project_id": project_id,
                    "aspect": aspect_label,
                    "multiplier": multiplier_label,
                },
            }

        return {
            "error": "Generate request not captured. Check browser.",
            "debug": {
                "responses": response_log,
                "project_id": project_id,
                "body_excerpt": body_excerpt[:800] if isinstance(body_excerpt, str) else "",
            },
        }

    async def _generate_via_cdp_raw(
        self,
        prompt: str,
        project_id: str,
        aspect: str,
        model_key: str,
        batch_id: str,
        session_id: str,
        seed: int,
    ) -> dict:
        aspect_label = self._flow_aspect_label(aspect)
        async with open_flow_cdp_session(self._cdp_url) as session:
            await session.open_project(project_id)
            await session.ensure_video_generation_surface(
                aspect_label=aspect_label,
                multiplier_label="x1",
            )
            await session.dismiss_transient_overlays()
            await session.set_prompt_text(prompt)
            try:
                await session.click_generate_button()
            except Exception:
                await session.submit_generation_shortcut()
            payload = await session.wait_for_generate_response(timeout_seconds=45)
        if isinstance(payload, dict):
            return payload
        return {
            "error": "Generate request not captured. Check browser.",
            "debug": {
                "project_id": project_id,
                "aspect": aspect_label,
                "multiplier": "x1",
            },
        }

    # ── Image to Video ───────────────────────────────────────────────

    async def upload_image(self, image_path: str, project_id: str) -> dict:
        """Upload an image to Flow."""
        img_bytes = Path(image_path).read_bytes()
        b64 = base64.b64encode(img_bytes).decode()

        payload = {
            "clientContext": {
                "projectId": project_id,
                "tool": "PINHOLE",
            },
            "imageBytes": b64,
        }

        resp = await self.client.post(
            f"{API_BASE}/flow/uploadImage",
            json=payload,
        )
        resp.raise_for_status()
        return resp.json()

    async def generate_image_to_video(
        self,
        prompt: str,
        project_id: str,
        start_image_path: str,
        end_image_path: str | None = None,
        aspect_ratio: str = "landscape",
        seed: int | None = None,
    ) -> dict:
        """Generate video from start image via CDP UI automation.

        Navigates to the project, uploads start image via UI,
        fills prompt, and clicks generate.
        """
        if not self._cdp_url:
            return {"error": "CDP URL required for image-to-video"}

        try:
            return await self._generate_image_to_video_via_cdp_raw(
                prompt=prompt,
                project_id=project_id,
                start_image_path=start_image_path,
                end_image_path=end_image_path,
                aspect_ratio=aspect_ratio,
                seed=seed,
            )
        except Exception:
            return await self._generate_image_to_video_via_cdp_playwright(
                prompt=prompt,
                project_id=project_id,
                start_image_path=start_image_path,
                end_image_path=end_image_path,
                aspect_ratio=aspect_ratio,
                seed=seed,
            )

    async def _generate_image_to_video_via_cdp_playwright(
        self,
        prompt: str,
        project_id: str,
        start_image_path: str,
        end_image_path: str | None = None,
        aspect_ratio: str = "landscape",
        seed: int | None = None,
    ) -> dict:
        """Generate video from start image via Playwright CDP UI automation."""

        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(self._cdp_url)
            ctx = browser.contexts[0]
            page = None
            for pg in ctx.pages:
                if "labs.google" in pg.url or "flow" in pg.url:
                    page = pg
                    break
            if not page:
                await browser.close()
                return {"error": "No Flow tab found"}

            # Navigate to project
            project_url = f"https://labs.google/fx/id/tools/flow/project/{project_id}"
            if project_id not in page.url:
                await page.goto(project_url, wait_until="domcontentloaded", timeout=30000)
                await page.wait_for_timeout(3000)

            # Set up network intercept
            result_holder = {"data": None}

            async def on_response(response):
                if result_holder["data"]:
                    return
                try:
                    url = response.url
                    if "batchAsyncGenerateVideo" in url and response.status == 200:
                        body = await response.text()
                        result_holder["data"] = json.loads(body)
                except Exception:
                    pass

            page.on("response", on_response)

            try:
                # Upload start image via file input
                # Flow has an "add media" or "+" button for ingredients
                # We need to find the file input and set the image
                
                # First, find and click the "add ingredient" / start frame area
                # Look for the start frame upload area
                add_btns = page.locator('button:has-text("Tambahkan Media"), button:has-text("Add Media"), button:has-text("add")')
                try:
                    await add_btns.first.click(timeout=5000)
                    await page.wait_for_timeout(1000)
                except Exception:
                    pass

                # Find file input and upload the image
                file_input = page.locator('input[type="file"]').first
                await file_input.set_input_files(start_image_path)
                await page.wait_for_timeout(3000)

                # Fill prompt
                prompt_input = page.locator('[contenteditable="true"]').first
                await prompt_input.click()
                await prompt_input.fill(prompt)
                await page.wait_for_timeout(500)

                # Click generate
                generate_btn = None
                for selector in [
                    'button:has-text("Buat")',
                    'button:has-text("Generate")',
                    'button:has-text("Create")',
                ]:
                    try:
                        btn = page.locator(selector).first
                        if await btn.is_visible(timeout=1000):
                            generate_btn = btn
                            break
                    except Exception:
                        continue

                if not generate_btn:
                    page.remove_listener("response", on_response)
                    await browser.close()
                    return {"error": "Could not find generate button"}

                await generate_btn.click()
                print("  Clicked generate button")

                # Wait for API response
                for _ in range(30):
                    if result_holder["data"]:
                        break
                    await page.wait_for_timeout(1000)

            finally:
                page.remove_listener("response", on_response)

            await browser.close()

        if result_holder["data"]:
            return result_holder["data"]

        return {"error": "Generate request not captured"}

    async def _generate_image_to_video_via_cdp_raw(
        self,
        prompt: str,
        project_id: str,
        start_image_path: str,
        end_image_path: str | None = None,
        aspect_ratio: str = "landscape",
        seed: int | None = None,
    ) -> dict:
        image_bytes_b64 = base64.b64encode(Path(start_image_path).read_bytes()).decode()
        expression = self._build_image_to_video_expression(
            prompt=prompt,
            project_id=project_id,
            image_bytes_b64=image_bytes_b64,
        )
        payload = await evaluate_on_flow_page(self._cdp_url, expression)
        return payload if isinstance(payload, dict) else {"error": "Generate request not captured"}

    # ── Poll Status ──────────────────────────────────────────────────

    async def check_status(self, media_name: str, project_id: str) -> dict:
        payload = {
            "media": [
                {"name": media_name, "projectId": project_id},
            ],
        }
        resp = await self.client.post(
            f"{API_BASE}/video:batchCheckAsyncVideoGenerationStatus",
            json=payload,
        )
        resp.raise_for_status()
        return resp.json()

    async def wait_for_completion(
        self,
        media_name: str,
        project_id: str,
        timeout: int = 300,
        poll_interval: int = 10,
    ) -> dict:
        """Poll until video generation completes."""
        start = time.monotonic()

        while time.monotonic() - start < timeout:
            result = self.check_status(media_name, project_id)
            if asyncio.iscoroutine(result):
                result = await result

            media_list = result.get("media", [])
            if media_list:
                media = media_list[0]
                metadata = media.get("mediaMetadata", {})
                # Status is nested: mediaMetadata.mediaStatus.mediaGenerationStatus
                media_status = metadata.get("mediaStatus", {})
                status = media_status.get(
                    "mediaGenerationStatus",
                    metadata.get("status", "PENDING"),
                )
                elapsed = int(time.monotonic() - start)
                print(f"  [{elapsed}s] {status}")

                if "SUCCESSFUL" in status or "COMPLETED" in status or "COMPLETE" in status:
                    return media
                if "FAILED" in status or "ERROR" in status:
                    print(f"  Generation failed: {status}")
                    return media

            await asyncio.sleep(poll_interval)

        print(f"  Timeout after {timeout}s")
        return {}

    # ── Upsample ─────────────────────────────────────────────────────

    async def upsample_video(
        self, media_name: str, project_id: str
    ) -> dict:
        """Upsample video to 1080p."""
        batch_id = str(uuid.uuid4())

        payload = {
            "mediaGenerationContext": {"batchId": batch_id},
            "clientContext": {
                "projectId": project_id,
                "tool": "PINHOLE",
                "userPaygateTier": "PAYGATE_TIER_ONE",
                "sessionId": f";{int(time.time() * 1000)}",
            },
            "requests": [
                {
                    "mediaId": media_name,
                    "videoModelKey": "veo_3_1_upsampler_1080p",
                },
            ],
        }

        resp = await self.client.post(
            f"{API_BASE}/video:batchAsyncGenerateVideoUpsampleVideo",
            json=payload,
        )

        if resp.status_code != 200:
            print(f"  Upsample HTTP {resp.status_code}: {resp.text[:300]}")
            return {"error": resp.text}

        return resp.json()

    # ── Download ─────────────────────────────────────────────────────

    async def get_media_url(self, media_name: str, project_id: str | None = None) -> str | None:
        """Get download URL for a media item.

        The TRPC redirect endpoint needs cookie auth, so we use CDP
        to get the signed GCS URL.
        """
        # Try direct HTTP first
        try:
            resp = await self.client.get(
                f"{TRPC_BASE}/media.getMediaUrlRedirect?name={media_name}",
                follow_redirects=False,
            )
            if resp.status_code == 307:
                return resp.headers.get("location")
        except Exception:
            pass

        # Fallback: use CDP to get the URL
        if self._cdp_url:
            media_url = await self._get_media_url_via_cdp(media_name)
            if media_url:
                return media_url
            if project_id:
                return await self._get_media_url_via_edit_page(media_name, project_id)

        return None

    async def _get_media_url_via_cdp(self, media_name: str) -> str | None:
        """Get media download URL by navigating to redirect endpoint in new tab."""
        try:
            return await self._get_media_url_via_cdp_raw(media_name)
        except Exception:
            return await self._get_media_url_via_cdp_playwright(media_name)

    async def _get_media_url_via_cdp_playwright(self, media_name: str) -> str | None:
        """Get media download URL via browser cookies from the active CDP session."""
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(self._cdp_url)
            ctx = browser.contexts[0]
            try:
                cookies = await ctx.cookies("https://labs.google")
                cookie_jar = {
                    str(cookie.get("name") or ""): str(cookie.get("value") or "")
                    for cookie in cookies
                    if str(cookie.get("name") or "")
                }
                redirect_url = (
                    f"https://labs.google/fx/api/trpc/media.getMediaUrlRedirect"
                    f"?name={media_name}"
                )
                async with httpx.AsyncClient(
                    follow_redirects=False,
                    timeout=30,
                    headers={
                        "User-Agent": (
                            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                            "AppleWebKit/537.36 (KHTML, like Gecko) "
                            "Chrome/146.0.0.0 Safari/537.36"
                        )
                    },
                ) as http_client:
                    resp = await http_client.get(redirect_url, cookies=cookie_jar)
                if resp.status_code in (301, 302, 303, 307, 308):
                    final_url = str(resp.headers.get("location") or "").strip()
                    if "storage.googleapis.com" in final_url:
                        return final_url
                return None
            except Exception as exc:
                print(f"  CDP URL fetch error: {exc}")
                return None
            finally:
                await browser.close()

    async def _get_media_url_via_cdp_raw(self, media_name: str) -> str | None:
        payload = await evaluate_on_flow_page(
            self._cdp_url,
            f"""
            (async () => {{
              try {{
                const response = await fetch(
                  '/fx/api/trpc/media.getMediaUrlRedirect?name=' + encodeURIComponent({json.dumps(media_name)}),
                  {{
                    credentials: 'include',
                    redirect: 'follow',
                  }}
                );
                return response.url || null;
              }} catch (error) {{
                return null;
              }}
            }})()
            """,
        )
        value = str(payload).strip() if payload is not None else ""
        return value or None

    async def _get_media_url_via_edit_page(self, media_name: str, project_id: str) -> str | None:
        status = await self.check_status(media_name, project_id)
        media_items = status.get("media", [])
        media = media_items[0] if media_items else {}
        workflow_id = str(media.get("workflowId") or "").strip()
        if not workflow_id:
            return None

        async with open_flow_cdp_session(self._cdp_url) as session:
            await session.send(
                "Page.navigate",
                {
                    "url": (
                        f"https://labs.google/fx/id/tools/flow/project/{project_id}"
                        f"/edit/{workflow_id}"
                    )
                },
            )
            await asyncio.sleep(3)
            event = await session.wait_for_event(
                lambda queued_event: queued_event.get("method") in {
                    "Network.requestWillBeSent",
                    "Network.responseReceived",
                }
                and (
                    "storage.googleapis.com/ai-sandbox-videofx/video/"
                    in str(
                        (
                            queued_event.get("params", {}).get("request", {}).get("url")
                            or queued_event.get("params", {}).get("response", {}).get("url")
                            or ""
                        )
                    )
                ),
                timeout_seconds=5,
            )
            if event:
                params = event.get("params", {})
                request_url = str(params.get("request", {}).get("url") or "").strip()
                response_url = str(params.get("response", {}).get("url") or "").strip()
                if response_url or request_url:
                    return response_url or request_url
            clicked = await session.evaluate(
                """
                (() => {
                  const button = Array.from(document.querySelectorAll('button')).find((candidate) => {
                    const text = ((candidate.textContent || '') + ' ' + (candidate.getAttribute('aria-label') || '')).toLowerCase();
                    const visible = candidate.offsetParent !== null || getComputedStyle(candidate).position === 'fixed';
                    return visible && !candidate.disabled && (text.includes('download') || text.includes('unduh'));
                  });
                  if (!button) return false;
                  button.click();
                  return true;
                })()
                """
            )
            if not clicked:
                return None

            event = await session.wait_for_event(
                lambda queued_event: queued_event.get("method") in {
                    "Network.requestWillBeSent",
                    "Network.responseReceived",
                }
                and (
                    "storage.googleapis.com"
                    in str(
                        (
                            queued_event.get("params", {}).get("request", {}).get("url")
                            or queued_event.get("params", {}).get("response", {}).get("url")
                            or ""
                        )
                    )
                ),
                timeout_seconds=20,
            )
            if not event:
                return None
            params = event.get("params", {})
            request_url = str(params.get("request", {}).get("url") or "").strip()
            response_url = str(params.get("response", {}).get("url") or "").strip()
            return response_url or request_url or None

    async def download_video(
        self,
        media_name: str,
        output_dir: str = "outputs",
        project_id: str | None = None,
    ) -> str | None:
        """Download video by media name."""
        url = await self.get_media_url(media_name, project_id=project_id)
        if not url:
            print(f"  Could not get URL for {media_name}")
            return None

        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        filepath = out_path / f"flow_{media_name}.mp4"

        async with httpx.AsyncClient(timeout=120) as dl_client:
            resp = await dl_client.get(url)
            if resp.status_code in (200, 206):
                filepath.write_bytes(resp.content)
                size_mb = len(resp.content) / 1024 / 1024
                print(f"  Saved: {filepath} ({size_mb:.1f} MB)")
                return str(filepath)
            else:
                print(f"  Download failed: HTTP {resp.status_code}")
                return None


# ── CLI ──────────────────────────────────────────────────────────────

async def cmd_credits(client: FlowAPIClient, args):
    data = await client.get_credits()
    print(f"Credits: {data.get('credits', '?')}")
    print(f"Tier: {data.get('userPaygateTier', '?')}")
    print(f"SKU: {data.get('sku', '?')}")


def _print_generation_error(prefix: str, result: dict[str, Any]) -> None:
    err = result.get("error")
    debug = result.get("debug")
    if isinstance(err, str):
        print(f"{prefix}: {err[:200]}")
    else:
        print(f"{prefix}: {json.dumps(err, indent=2)[:300]}")
    if debug:
        print("  Debug:")
        print(json.dumps(debug, indent=2, ensure_ascii=False)[:2000])


async def cmd_generate(client: FlowAPIClient, args):
    # Check credits first
    credits_data = await client.get_credits()
    credits = credits_data.get("credits", 0)
    print(f"Credits available: {credits}")

    if credits < 20:
        print("Not enough credits (need 20 per video).")
        return

    # Create project
    print(f"Creating project...")
    project_id = await client.create_project()
    print(f"  Project: {project_id}")

    # Generate
    print(f"Generating video...")
    print(f"  Prompt: {args.prompt}")
    print(f"  Aspect: {args.aspect}")
    print(f"  Model: {args.model}")

    result = await client.generate_text_to_video(
        prompt=args.prompt,
        project_id=project_id,
        aspect_ratio=args.aspect,
        model=args.model,
    )

    if "error" in result:
        _print_generation_error("Generation failed", result)
        return

    operations = result.get("operations", [])
    if not operations:
        print("No operations returned.")
        return

    media_name = operations[0]["operation"]["name"]
    remaining = result.get("remainingCredits", "?")
    print(f"  Media: {media_name}")
    print(f"  Credits remaining: {remaining}")

    # Poll for completion
    print(f"\nWaiting for generation...")
    media = await client.wait_for_completion(media_name, project_id)

    if not media:
        print("Generation did not complete.")
        return

    # Download
    if args.download:
        print(f"\nDownloading video...")
        await client.download_video(media_name, args.output_dir, project_id=project_id)

    # Upsample if requested
    if args.upsample:
        print(f"\nUpsampling to 1080p...")
        up_result = await client.upsample_video(media_name, project_id)
        if "error" not in up_result:
            up_ops = up_result.get("operations", [])
            if up_ops:
                up_name = up_ops[0]["operation"]["name"]
                print(f"  Upsample media: {up_name}")
                print(f"  Waiting for upsample...")
                up_media = await client.wait_for_completion(up_name, project_id)
                if up_media and args.download:
                    print(f"  Downloading 1080p...")
                    await client.download_video(up_name, args.output_dir, project_id=project_id)


async def cmd_download(client: FlowAPIClient, args):
    """Download a video by media name."""
    print(f"Downloading {args.media_name}...")
    path = await client.download_video(args.media_name, args.output_dir)
    if path:
        print(f"Done: {path}")
    else:
        print("Download failed.")


async def cmd_chain(client: FlowAPIClient, args):
    """Generate chained video segments with last frame → start image."""
    prompts = [p.strip() for p in args.prompts.split("|") if p.strip()]
    if not prompts:
        print("No prompts provided. Separate with | character.")
        return

    # Check credits
    credits_data = await client.get_credits()
    credits = credits_data.get("credits", 0)
    needed = len(prompts) * 20
    print(f"Credits: {credits} available, {needed} needed for {len(prompts)} segments")
    if credits < needed:
        print(f"Not enough credits.")
        return

    # Create project
    project_title = args.title or "Chain " + time.strftime("%b %d - %H:%M")
    print(f"\nCreating project: {project_title}")
    project_id = await client.create_project(project_title)
    print(f"  Project: {project_id}")

    segment_paths = []
    last_frame_path = None
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    for i, prompt in enumerate(prompts):
        print(f"\n{'='*60}")
        print(f"Segment {i+1}/{len(prompts)}")
        print(f"  Prompt: {prompt}")
        print(f"{'='*60}")

        if i == 0:
            # First segment: text-to-video
            print("  Mode: text-to-video")
            result = await client.generate_text_to_video(
                prompt=prompt,
                project_id=project_id,
                aspect_ratio=args.aspect,
                model=args.model,
            )
        else:
            # Subsequent segments: image-to-video with last frame
            print(f"  Mode: image-to-video (start frame from segment {i})")
            result = await client.generate_image_to_video(
                prompt=prompt,
                project_id=project_id,
                start_image_path=last_frame_path,
                aspect_ratio=args.aspect,
            )

        if "error" in result:
            _print_generation_error("  Generation failed", result)
            break

        operations = result.get("operations", [])
        if not operations:
            print("  No operations returned.")
            break

        media_name = operations[0]["operation"]["name"]
        remaining = result.get("remainingCredits", "?")
        print(f"  Media: {media_name}")
        print(f"  Credits remaining: {remaining}")

        # Wait for completion
        print(f"  Waiting for generation...")
        media = await client.wait_for_completion(media_name, project_id)
        if not media:
            print(f"  Segment {i+1} did not complete.")
            break

        status = media.get("mediaMetadata", {}).get("mediaStatus", {}).get(
            "mediaGenerationStatus", ""
        )
        if "FAILED" in status:
            print(f"  Segment {i+1} failed: {status}")
            break

        # Download segment
        print(f"  Downloading segment {i+1}...")
        seg_path = await client.download_video(media_name, str(output_dir), project_id=project_id)
        if not seg_path:
            print(f"  Download failed for segment {i+1}")
            break

        segment_paths.append(seg_path)

        # Extract last frame for next segment
        if i < len(prompts) - 1:
            print(f"  Extracting last frame...")
            try:
                last_frame_path = extract_last_frame(
                    seg_path,
                    str(output_dir / f"segment_{i+1}_last_frame.png"),
                )
                print(f"  Last frame: {last_frame_path}")
            except Exception as exc:
                print(f"  Failed to extract last frame: {exc}")
                break

    # Concat all segments
    if len(segment_paths) > 1:
        print(f"\n{'='*60}")
        print(f"Concatenating {len(segment_paths)} segments...")
        final_path = str(output_dir / f"flow_chain_{project_id[:8]}.mp4")
        try:
            concat_videos(segment_paths, final_path)
            print(f"  Final video: {final_path}")
        except Exception as exc:
            print(f"  Concat failed: {exc}")
            print(f"  Individual segments saved in {output_dir}")
    elif segment_paths:
        print(f"\nOnly 1 segment completed: {segment_paths[0]}")
    else:
        print(f"\nNo segments completed.")


async def main():
    parser = argparse.ArgumentParser(description="Google Flow API Client")
    parser.add_argument("--token", help="Google access token (ya29.xxx)")
    parser.add_argument("--cdp-url", help="Chrome CDP URL to auto-extract token")

    sub = parser.add_subparsers(dest="command", required=True)

    # credits
    sub.add_parser("credits", help="Check remaining credits")

    # generate
    gen_p = sub.add_parser("generate", help="Generate text-to-video")
    gen_p.add_argument("--prompt", "-p", required=True, help="Video prompt")
    gen_p.add_argument(
        "--aspect", "-a", default="landscape",
        choices=["landscape", "portrait", "square", "16:9", "9:16", "1:1"],
    )
    gen_p.add_argument("--model", "-m", default="veo3.1", choices=list(MODELS.keys()))
    gen_p.add_argument("--download", "-d", action="store_true", default=True)
    gen_p.add_argument("--upsample", "-u", action="store_true", help="Upsample to 1080p")
    gen_p.add_argument("--output-dir", "-o", default="outputs")

    # download
    dl_p = sub.add_parser("download", help="Download a video by media name")
    dl_p.add_argument("--media-name", "-n", required=True, help="Media name/ID")
    dl_p.add_argument("--output-dir", "-o", default="outputs")

    # chain
    chain_p = sub.add_parser("chain", help="Generate chained video segments")
    chain_p.add_argument(
        "--prompts", "-p", required=True,
        help='Pipe-separated prompts: "prompt 1|prompt 2|prompt 3"',
    )
    chain_p.add_argument("--title", "-t", help="Project title")
    chain_p.add_argument(
        "--aspect", "-a", default="landscape",
        choices=["landscape", "portrait", "square", "16:9", "9:16", "1:1"],
    )
    chain_p.add_argument("--model", "-m", default="veo3.1", choices=list(MODELS.keys()))
    chain_p.add_argument("--output-dir", "-o", default="outputs")

    args = parser.parse_args()

    # Get token
    token = args.token
    if not token and args.cdp_url:
        print("Fetching token from CDP...")
        token = await FlowAPIClient.get_token_from_cdp(args.cdp_url)
        print(f"  Token: {token[:30]}... ({len(token)} chars)")
    if not token:
        parser.error("Provide --token or --cdp-url")

    client = FlowAPIClient(access_token=token, cdp_url=args.cdp_url)
    try:
        commands = {
            "credits": cmd_credits,
            "generate": cmd_generate,
            "download": cmd_download,
            "chain": cmd_chain,
        }
        await commands[args.command](client, args)
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
