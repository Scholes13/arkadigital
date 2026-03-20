r"""Sora API Client via CDP-proxied browser fetch.

Bypasses Cloudflare by executing fetch() calls inside the browser context
via Playwright CDP. The browser handles cookies, Cloudflare clearance,
and TLS fingerprinting automatically.

Usage:
  1) Start Chrome CDP:
     powershell -ExecutionPolicy Bypass -File scripts\start_chrome_cdp_sora_dedicated.ps1

  2) Login to Sora at https://sora.chatgpt.com/library

  3) Generate video:
     .\.venv\Scripts\python.exe scripts\sora_api_client.py generate --prompt "A cat playing piano"

  4) Check task status:
     .\.venv\Scripts\python.exe scripts\sora_api_client.py status --task-id task_01km...

  5) List recent tasks:
     .\.venv\Scripts\python.exe scripts\sora_api_client.py list

  6) Download video:
     .\.venv\Scripts\python.exe scripts\sora_api_client.py download --gen-id gen_01km...
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path


# ── Aspect ratio → (width, height) mapping ──────────────────────────
ASPECT_RATIOS = {
    "16:9": (1280, 720),
    "9:16": (720, 1280),
    "1:1": (1080, 1080),
    "3:2": (1080, 720),
    "2:3": (720, 1080),
}

# ── Duration → n_frames mapping (from observed browser values) ───────
DURATION_FRAMES = {
    "5s": 150,
    "10s": 300,
    "15s": 450,
    "20s": 600,
}


class SoraAPIClient:
    """Execute Sora API calls through a CDP-connected browser."""

    def __init__(self, cdp_url: str = "http://127.0.0.1:9333"):
        self.cdp_url = cdp_url
        self._browser = None
        self._context = None
        self._page = None

    async def connect(self):
        """Connect to Chrome via CDP and find the Sora tab."""
        from playwright.async_api import async_playwright

        self._pw = await async_playwright().start()

        try:
            self._browser = await self._pw.chromium.connect_over_cdp(self.cdp_url)
        except Exception as exc:
            print(f"Gagal connect ke Chrome CDP: {exc}")
            print("Pastikan Chrome jalan dengan --remote-debugging-port")
            raise

        if not self._browser.contexts:
            raise RuntimeError("Tidak ada browser context.")

        self._context = self._browser.contexts[0]

        # Find Sora page
        for page in self._context.pages:
            if any(d in page.url for d in ("sora.chatgpt.com", "sora.com")):
                self._page = page
                break

        if self._page is None:
            raise RuntimeError(
                "Tidak ada tab Sora. Buka https://sora.chatgpt.com/library dulu."
            )

        print(f"Connected to: {self._page.url}")

        # Extract access token from browser session
        await self._refresh_access_token()

    async def _refresh_access_token(self):
        """Extract the access token by navigating to the auth session endpoint.

        We open the auth/session URL in the same origin context to avoid CORS,
        or intercept the token from an existing network request.
        """
        print("Fetching access token...")
        self._access_token = None

        # Strategy 1: Use the sora.chatgpt.com auth session endpoint
        # (same origin, no CORS issues)
        for auth_url in [
            "https://sora.chatgpt.com/api/auth/session",
            "https://sora.com/api/auth/session",
        ]:
            token_result = await self._page.evaluate("""
                async (url) => {
                    try {
                        const resp = await fetch(url, { credentials: 'include' });
                        if (!resp.ok) return { error: `HTTP ${resp.status}`, url };
                        const text = await resp.text();
                        try {
                            return { data: JSON.parse(text), url };
                        } catch(e) {
                            return { error: 'not json', body: text.substring(0, 200), url };
                        }
                    } catch (e) {
                        return { error: e.message, url };
                    }
                }
            """, auth_url)

            if isinstance(token_result, dict):
                data = token_result.get("data", {})
                if isinstance(data, dict) and data.get("accessToken"):
                    self._access_token = data["accessToken"]
                    print(f"  Access token from {auth_url} ({len(self._access_token)} chars)")
                    return

        # Strategy 2: Intercept token by triggering a navigation and capturing
        # the Authorization header from a real API request
        print("  Trying token intercept via network capture...")
        token_future = asyncio.get_event_loop().create_future()

        def on_request(request):
            if token_future.done():
                return
            auth = request.headers.get("authorization", "")
            if auth.startswith("Bearer ey"):
                token_future.set_result(auth.removeprefix("Bearer "))

        self._page.on("request", on_request)

        try:
            # Trigger a lightweight API call by navigating within Sora
            await self._page.evaluate("""
                () => fetch('/backend/feed/videos?limit=1', {
                    credentials: 'include'
                }).catch(() => {})
            """)

            # Also try reloading to trigger auth header
            try:
                self._access_token = await asyncio.wait_for(
                    token_future, timeout=5.0
                )
                print(f"  Access token intercepted ({len(self._access_token)} chars)")
                return
            except asyncio.TimeoutError:
                pass
        finally:
            self._page.remove_listener("request", on_request)

        # Strategy 3: Navigate to chatgpt.com/api/auth/session in a new page
        # (same browser context, so cookies are shared)
        print("  Trying auth via new tab...")
        new_page = await self._context.new_page()
        try:
            resp = await new_page.goto(
                "https://chatgpt.com/api/auth/session",
                wait_until="domcontentloaded",
                timeout=15000,
            )
            if resp and resp.ok:
                body = await new_page.evaluate("() => document.body.innerText")
                try:
                    data = json.loads(body)
                    if data.get("accessToken"):
                        self._access_token = data["accessToken"]
                        print(f"  Access token from new tab ({len(self._access_token)} chars)")
                        return
                except (json.JSONDecodeError, TypeError):
                    pass
        except Exception as exc:
            print(f"  New tab auth failed: {exc}")
        finally:
            await new_page.close()

        if not self._access_token:
            print("  WARNING: Could not obtain access token automatically.")
            print("  You can provide it manually with --token flag.")

    async def _get_device_id(self) -> str:
        """Get oai-device-id from cookies or localStorage."""
        did = await self._page.evaluate("""
            () => {
                // Check cookies
                const match = document.cookie.match(/oai-did=([^;]+)/);
                if (match) return match[1];
                // Check localStorage
                const stable = localStorage.getItem('statsig.stable_id.479023936');
                if (stable) return JSON.parse(stable);
                return '';
            }
        """)
        return did or ""

    async def _get_sentinel_token(self) -> str | None:
        """Get sentinel token by intercepting the browser's sentinel flow.

        The sentinel token requires proof-of-work computation that runs
        in the browser's JS engine. We trigger it by calling the sentinel
        endpoint from within the browser context via an iframe approach,
        or by intercepting the token from a real request.
        """
        print("  Fetching sentinel token...")

        # Approach: intercept sentinel token from a network request
        # We trigger a lightweight action that causes the frontend to
        # fetch a sentinel token, then capture it.
        sentinel_token = await self._page.evaluate("""
            async () => {
                try {
                    // The Sora frontend uses an iframe at chatgpt.com to get sentinel tokens.
                    // We can call the sentinel endpoint directly from a chatgpt.com context.
                    // First, find the sentinel iframe
                    const frames = document.querySelectorAll('iframe');
                    for (const frame of frames) {
                        if (frame.src && frame.src.includes('sentinel')) {
                            // Found sentinel iframe - but we can't access cross-origin
                            break;
                        }
                    }

                    // Alternative: Use the window.__NEXT_DATA__ or global state
                    // to find the sentinel chat requirements function
                    if (window.__sentinelProvider) {
                        const token = await window.__sentinelProvider.getToken();
                        if (token) return JSON.stringify(token);
                    }

                    return null;
                } catch(e) {
                    return null;
                }
            }
        """)

        if sentinel_token:
            print(f"  Sentinel token obtained")
            return sentinel_token

        # Fallback: intercept from network by triggering page reload
        # and capturing the sentinel request/response
        print("  Intercepting sentinel from network...")
        token_future = asyncio.get_event_loop().create_future()

        async def on_response(response):
            if token_future.done():
                return
            if "sentinel/req" in response.url and response.status == 200:
                try:
                    body = await response.json()
                    if body.get("token"):
                        # Build the sentinel header value as the browser does
                        sentinel_value = body["token"]
                        token_future.set_result(sentinel_value)
                except Exception:
                    pass

        self._page.on("response", on_response)

        try:
            # Trigger a sentinel fetch by making the browser think it needs one
            # Navigate to library which triggers sentinel prefetch
            await self._page.evaluate("""
                () => {
                    // Trigger a soft navigation to force sentinel refresh
                    const event = new PopStateEvent('popstate');
                    window.dispatchEvent(event);
                }
            """)

            try:
                result = await asyncio.wait_for(token_future, timeout=8.0)
                print(f"  Sentinel token intercepted ({len(result)} chars)")
                return result
            except asyncio.TimeoutError:
                print("  Sentinel token timeout - trying without it")
                return None
        finally:
            self._page.remove_listener("response", on_response)

    async def close(self):
        """Disconnect (does not close browser)."""
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()

    async def _fetch(
        self,
        url: str,
        method: str = "GET",
        body: dict | None = None,
        extra_headers: dict | None = None,
    ) -> dict:
        """Execute a fetch() call inside the browser and return parsed response.

        This bypasses Cloudflare because the browser already has cf_clearance
        and handles all cookie/TLS requirements. Automatically injects
        Authorization header and fetches a fresh sentinel token for mutations.
        """
        # Build headers with auth token
        merged_headers = {}
        if self._access_token:
            merged_headers["Authorization"] = f"Bearer {self._access_token}"
            merged_headers["oai-language"] = "en-US"
            merged_headers["oai-device-id"] = await self._get_device_id()
        if extra_headers:
            merged_headers.update(extra_headers)

        # For mutation requests, fetch sentinel token first
        is_mutation = method.upper() in ("POST", "PUT", "PATCH", "DELETE")
        if is_mutation and "backend/video_gen" in url:
            sentinel = await self._get_sentinel_token()
            if sentinel:
                merged_headers["openai-sentinel-token"] = sentinel

        js_code = """
        async ([url, method, body, extraHeaders]) => {
            const headers = {
                'Content-Type': 'application/json',
                ...extraHeaders
            };

            const opts = { method, headers, credentials: 'include' };
            if (body && method !== 'GET') {
                opts.body = JSON.stringify(body);
            }

            const resp = await fetch(url, opts);
            const contentType = resp.headers.get('content-type') || '';

            let data;
            if (contentType.includes('json')) {
                data = await resp.json();
            } else {
                data = await resp.text();
            }

            return {
                status: resp.status,
                statusText: resp.statusText,
                contentType: contentType,
                data: data
            };
        }
        """
        result = await self._page.evaluate(
            js_code,
            [url, method, body, merged_headers],
        )

        if result["status"] >= 400:
            print(f"  HTTP {result['status']} {result['statusText']}")
            if isinstance(result["data"], dict):
                print(f"  Response: {json.dumps(result['data'], indent=2, default=str)[:500]}")
            elif isinstance(result["data"], str):
                print(f"  Response: {result['data'][:500]}")

        return result

    # ── API Methods ──────────────────────────────────────────────────

    async def generate_video(
        self,
        prompt: str,
        n_variants: int = 2,
        aspect_ratio: str = "9:16",
        duration: str = "10s",
        model: str = "turbo",
    ) -> dict:
        """Submit a video generation request by driving the browser UI.

        Instead of calling the API directly (which requires sentinel tokens),
        we fill the prompt into the Sora composer and click Create.
        Then we monitor via API for the new task.
        """
        width, height = ASPECT_RATIOS.get(aspect_ratio, (720, 1280))
        n_frames = DURATION_FRAMES.get(duration, 150)

        print(f"Generating video...")
        print(f"  Prompt: {prompt}")
        print(f"  Aspect: {aspect_ratio} ({width}x{height})")
        print(f"  Duration: {duration} ({n_frames} frames)")
        print(f"  Variants: {n_variants}")
        print(f"  Model: {model}")

        # Step 1: Record current time to detect new tasks
        import datetime
        pre_time = datetime.datetime.now(datetime.timezone.utc).isoformat()

        # Also get first task ID to compare
        pre_tasks = await self._fetch(
            "https://sora.chatgpt.com/backend/v2/list_tasks?limit=3",
        )
        first_task_id = None
        if pre_tasks["status"] == 200 and isinstance(pre_tasks["data"], dict):
            tasks_list = pre_tasks["data"].get("task_responses", pre_tasks["data"].get("data", []))
            if tasks_list:
                first_task_id = tasks_list[0].get("id")

        # Step 2: Navigate to library if not already there
        current_url = self._page.url
        if "/library" not in current_url:
            print("  Navigating to library...")
            await self._page.goto(
                "https://sora.chatgpt.com/library",
                wait_until="domcontentloaded",
                timeout=30000,
            )
            await self._page.wait_for_timeout(2000)

        # Step 3: Set up network interception to catch the video_gen response
        task_id_holder = {"id": None}

        async def on_response(response):
            if task_id_holder["id"]:
                return
            try:
                if "backend/video_gen" in response.url and response.status == 200:
                    try:
                        body = await response.text()
                        data = json.loads(body)
                        if data.get("id"):
                            task_id_holder["id"] = data["id"]
                            print(f"  Intercepted task: {data['id']}")
                    except Exception:
                        pass
            except Exception:
                pass

        self._page.on("response", on_response)

        # Step 4: Fill prompt and submit via Playwright native actions
        print("  Filling prompt in composer...")
        try:
            # Find and fill the textarea using Playwright selectors
            textarea = self._page.locator("textarea").first
            await textarea.wait_for(state="visible", timeout=10000)
            await textarea.click()
            await textarea.fill(prompt)
            await self._page.wait_for_timeout(500)

            # Click "Create video" button
            create_btn = self._page.locator('button:has-text("Create video")')
            await create_btn.wait_for(state="visible", timeout=5000)

            is_disabled = await create_btn.is_disabled()
            if is_disabled:
                print("  WARNING: Create button is disabled. Trying to enable...")
                # Re-focus and type to trigger React state
                await textarea.click()
                await textarea.press("Control+a")
                await textarea.type(prompt, delay=20)
                await self._page.wait_for_timeout(1000)

            await create_btn.click()
            print("  Clicked 'Create video' button")
        except Exception as exc:
            self._page.remove_listener("response", on_response)
            print(f"  UI automation failed: {exc}")
            return {"error": str(exc)}

        # Step 5: Wait for task — try network intercept first, then poll
        print("  Waiting for task to be created...")
        self._page.remove_listener("response", on_response)

        # Check if network intercept caught it
        if task_id_holder["id"]:
            task_id = task_id_holder["id"]
            print(f"\n  Task created: {task_id}")
            return {"id": task_id, "task_type": "video_gen"}

        # Poll list_tasks — wait a bit first for the request to complete
        await asyncio.sleep(5)

        for attempt in range(20):
            result = await self._fetch(
                "https://sora.chatgpt.com/backend/v2/list_tasks?limit=3",
            )
            if result["status"] == 200 and isinstance(result["data"], dict):
                tasks_list = result["data"].get("task_responses", result["data"].get("data", []))
                if tasks_list:
                    newest = tasks_list[0]
                    newest_id = newest.get("id")
                    if newest_id and newest_id != first_task_id:
                        print(f"\n  Task created: {newest_id}")
                        print(f"  Task type: {newest.get('task_type', 'unknown')}")
                        return newest

            # Also check if network intercept caught it in the meantime
            if task_id_holder["id"]:
                task_id = task_id_holder["id"]
                print(f"\n  Task created (intercepted): {task_id}")
                return {"id": task_id, "task_type": "video_gen"}

            await asyncio.sleep(3)

        print("  Could not detect new task after submit.")
        return {"error": "task_not_detected"}

    async def get_recent_tasks(self, limit: int = 20) -> dict:
        """Get recent generation tasks."""
        result = await self._fetch(
            f"https://sora.chatgpt.com/backend/v2/list_tasks?limit={limit}",
        )
        return result.get("data", result)

    async def get_task_status(self, task_id: str) -> dict:
        """Get status of a specific task by checking recent tasks."""
        result = await self._fetch(
            f"https://sora.chatgpt.com/backend/v2/list_tasks?limit=50",
        )

        if result["status"] == 200 and isinstance(result["data"], dict):
            tasks = result["data"].get("task_responses", result["data"].get("data", []))
            for task in tasks:
                if task.get("id") == task_id:
                    return task
            print(f"  Task {task_id} not found in recent tasks.")
            return {"error": "not_found", "task_id": task_id}

        return result

    async def get_feed(self, limit: int = 24) -> dict:
        """Get the video feed."""
        result = await self._fetch(
            f"https://sora.chatgpt.com/backend/feed/videos?limit={limit}",
        )
        return result.get("data", result)

    async def get_download_url(self, generation_id: str) -> str | None:
        """Get the download URL for a generation."""
        result = await self._fetch(
            f"https://sora.chatgpt.com/backend/generations/{generation_id}/download",
        )

        if result["status"] == 200 and isinstance(result["data"], dict):
            return result["data"].get("url")
        return None

    async def download_video(
        self, generation_id: str, output_dir: str = "outputs"
    ) -> str | None:
        """Download a generated video."""
        url = await self.get_download_url(generation_id)
        if not url:
            print(f"  Could not get download URL for {generation_id}")
            return None

        print(f"  Download URL obtained for {generation_id}")

        # Download via httpx (Azure Blob URLs don't need Cloudflare bypass)
        import httpx

        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        filename = f"{generation_id}.mp4"
        filepath = out_path / filename

        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.get(url)
            if resp.status_code == 200:
                filepath.write_bytes(resp.content)
                print(f"  Saved: {filepath} ({len(resp.content)} bytes)")
                return str(filepath)
            else:
                print(f"  Download failed: HTTP {resp.status_code}")
                return None

    async def wait_for_task(
        self,
        task_id: str,
        timeout: int = 600,
        poll_interval: int = 5,
    ) -> list[dict]:
        """Poll until task completes and return generation results."""
        print(f"\nWaiting for task {task_id}...")
        start = time.monotonic()

        while time.monotonic() - start < timeout:
            result = await self._fetch(
                f"https://sora.chatgpt.com/backend/v2/list_tasks?limit=20",
            )

            if result["status"] == 200 and isinstance(result["data"], dict):
                tasks = result["data"].get("task_responses", result["data"].get("data", []))
                for task in tasks:
                    if task.get("id") == task_id:
                        generations = task.get("generations", [])
                        status = task.get("status", "unknown")
                        n_done = sum(
                            1 for g in generations
                            if g.get("download_status") == "ready"
                            or g.get("status") in ("complete", "succeeded")
                        )
                        n_total = task.get("n_variants", len(generations))
                        elapsed = int(time.monotonic() - start)

                        print(
                            f"  [{elapsed}s] status={status} "
                            f"generations={n_done}/{n_total}"
                        )

                        if status in ("complete", "completed", "succeeded"):
                            return generations
                        if status in ("failed", "error"):
                            print(f"  Task failed!")
                            return generations
                        break

            await asyncio.sleep(poll_interval)

        print(f"  Timeout after {timeout}s")
        return []


# ── CLI ──────────────────────────────────────────────────────────────

async def cmd_generate(client: SoraAPIClient, args):
    """Generate video and optionally wait + download."""
    result = await client.generate_video(
        prompt=args.prompt,
        n_variants=args.variants,
        aspect_ratio=args.aspect,
        duration=args.duration,
        model=args.model,
    )

    if not isinstance(result, dict) or "id" not in result:
        print("Generation request failed.")
        return

    task_id = result["id"]

    if args.wait:
        generations = await client.wait_for_task(
            task_id, timeout=args.timeout
        )

        if args.download and generations:
            print(f"\nDownloading {len(generations)} generation(s)...")
            for gen in generations:
                gen_id = gen.get("id")
                if not gen_id:
                    continue

                # Get video URL directly from generation data
                video_url = None
                # Prefer source encoding (highest quality)
                encodings = gen.get("encodings", {})
                if encodings and encodings.get("source", {}).get("path"):
                    video_url = encodings["source"]["path"]
                elif gen.get("url"):
                    video_url = gen["url"]

                if video_url:
                    import httpx
                    out_path = Path(args.output_dir)
                    out_path.mkdir(parents=True, exist_ok=True)
                    filepath = out_path / f"{gen_id}.mp4"

                    print(f"  Downloading {gen_id}...")
                    async with httpx.AsyncClient(timeout=120) as hc:
                        resp = await hc.get(video_url)
                        if resp.status_code == 200:
                            filepath.write_bytes(resp.content)
                            size_mb = len(resp.content) / 1024 / 1024
                            print(f"  Saved: {filepath} ({size_mb:.1f} MB)")
                        else:
                            print(f"  Download failed: HTTP {resp.status_code}")
                else:
                    # Fallback to /download endpoint
                    await client.download_video(gen_id, args.output_dir)
    else:
        print(f"\nTask submitted. Check status with:")
        print(f"  python scripts/sora_api_client.py status --task-id {task_id}")


async def cmd_status(client: SoraAPIClient, args):
    """Check task status."""
    task = await client.get_task_status(args.task_id)
    print(json.dumps(task, indent=2, ensure_ascii=False, default=str))


async def cmd_list(client: SoraAPIClient, args):
    """List recent tasks."""
    result = await client.get_recent_tasks(limit=args.limit)

    if isinstance(result, dict) and "task_responses" in result:
        tasks = result["task_responses"]
    elif isinstance(result, dict) and "data" in result:
        tasks = result["data"]
    elif isinstance(result, list):
        tasks = result
    else:
        print(json.dumps(result, indent=2, default=str))
        return

    for task in tasks:
        tid = task.get("id", "?")
        status = task.get("status", "?")
        task_type = task.get("type", task.get("task_type", "?"))
        prompt = task.get("prompt", "")[:60]
        if not prompt and task.get("prompt_inputs"):
            prompt = task["prompt_inputs"][0].get("prompt", "")[:60]
        n_gens = len(task.get("generations", []))
        print(f"  {tid}  {status:<12} {task_type:<12} gens={n_gens}  {prompt}")


async def cmd_download(client: SoraAPIClient, args):
    """Download a specific generation."""
    path = await client.download_video(args.gen_id, args.output_dir)
    if path:
        print(f"Downloaded: {path}")


async def cmd_feed(client: SoraAPIClient, args):
    """Show video feed."""
    result = await client.get_feed(limit=args.limit)

    if isinstance(result, dict) and "data" in result:
        items = result["data"]
    elif isinstance(result, list):
        items = result
    else:
        print(json.dumps(result, indent=2, default=str))
        return

    for item in items:
        gid = item.get("id", "?")
        status = item.get("status", "?")
        url = item.get("url", "")[:80]
        print(f"  {gid}  {status:<12} {url}")


async def main():
    parser = argparse.ArgumentParser(description="Sora API Client via CDP")
    parser.add_argument(
        "--cdp-url",
        default="http://127.0.0.1:9333",
        help="Chrome CDP endpoint",
    )
    parser.add_argument(
        "--token",
        default=None,
        help="Manually provide Bearer access token (skip auto-detection)",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    # generate
    gen_p = sub.add_parser("generate", help="Generate a video")
    gen_p.add_argument("--prompt", "-p", required=True, help="Video prompt")
    gen_p.add_argument("--variants", "-n", type=int, default=2, help="Number of variants (default: 2)")
    gen_p.add_argument("--aspect", "-a", default="9:16", choices=ASPECT_RATIOS.keys(), help="Aspect ratio")
    gen_p.add_argument("--duration", "-d", default="10s", choices=DURATION_FRAMES.keys(), help="Duration")
    gen_p.add_argument("--model", "-m", default="turbo", choices=["turbo"], help="Model")
    gen_p.add_argument("--wait", "-w", action="store_true", help="Wait for completion")
    gen_p.add_argument("--download", action="store_true", help="Download after completion (implies --wait)")
    gen_p.add_argument("--timeout", type=int, default=600, help="Wait timeout in seconds")
    gen_p.add_argument("--output-dir", "-o", default="outputs", help="Download directory")

    # status
    stat_p = sub.add_parser("status", help="Check task status")
    stat_p.add_argument("--task-id", "-t", required=True, help="Task ID")

    # list
    list_p = sub.add_parser("list", help="List recent tasks")
    list_p.add_argument("--limit", "-l", type=int, default=20)

    # download
    dl_p = sub.add_parser("download", help="Download a generation")
    dl_p.add_argument("--gen-id", "-g", required=True, help="Generation ID")
    dl_p.add_argument("--output-dir", "-o", default="outputs")

    # feed
    feed_p = sub.add_parser("feed", help="Show video feed")
    feed_p.add_argument("--limit", "-l", type=int, default=24)

    args = parser.parse_args()

    # --download implies --wait
    if hasattr(args, "download") and args.download:
        args.wait = True

    client = SoraAPIClient(cdp_url=args.cdp_url)

    try:
        await client.connect()

        # Manual token override
        if args.token:
            client._access_token = args.token
            print(f"  Using manual token ({len(args.token)} chars)")

        commands = {
            "generate": cmd_generate,
            "status": cmd_status,
            "list": cmd_list,
            "download": cmd_download,
            "feed": cmd_feed,
        }

        await commands[args.command](client, args)
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
