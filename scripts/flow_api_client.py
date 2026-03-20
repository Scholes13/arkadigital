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
import time
import uuid
from pathlib import Path

import httpx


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

    # ── Auth ─────────────────────────────────────────────────────────

    @staticmethod
    async def get_token_from_cdp(cdp_url: str) -> str:
        """Extract access token from Flow browser session via CDP."""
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

    # ── Credits ──────────────────────────────────────────────────────

    async def get_credits(self) -> dict:
        resp = await self.client.get(f"{API_BASE}/credits?key={API_KEY}")
        resp.raise_for_status()
        return resp.json()

    # ── Project Management ───────────────────────────────────────────

    async def create_project(self, title: str | None = None) -> str:
        """Create project via TRPC. Falls back to generating a random project ID."""
        if not title:
            from datetime import datetime
            title = datetime.now().strftime("%b %d - %H:%M")

        try:
            resp = await self.client.post(
                f"{TRPC_BASE}/project.createProject",
                json={"json": {"projectTitle": title, "toolName": "PINHOLE"}},
            )
            resp.raise_for_status()
            data = resp.json()
            project_id = data["result"]["data"]["json"]["result"]["projectId"]
            return project_id
        except Exception:
            # TRPC needs cookie auth, not Bearer token.
            # If we have CDP, create via browser. Otherwise use a random UUID.
            if self._cdp_url:
                return await self._create_project_via_cdp(title)
            # Generate a random project ID — googleapis endpoints accept any UUID
            project_id = str(uuid.uuid4())
            print(f"  Using generated project ID: {project_id}")
            return project_id

    async def _create_project_via_cdp(self, title: str) -> str:
        """Create project via browser CDP."""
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

            if result:
                return result
            # Fallback
            project_id = str(uuid.uuid4())
            print(f"  Using generated project ID: {project_id}")
            return project_id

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

            # Navigate to project if needed
            if f"/project/{project_id}" not in page.url:
                await page.goto(
                    f"https://labs.google/fx/id/tools/flow/project/{project_id}",
                    wait_until="domcontentloaded",
                    timeout=30000,
                )
                await page.wait_for_timeout(3000)

            # Set up network intercept for the generate response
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
                # Find and fill the prompt input
                # Flow uses various input types - try multiple selectors
                prompt_input = None
                for selector in [
                    'textarea:not(.g-recaptcha-response)',
                    '[contenteditable="true"]',
                    'input[type="text"][placeholder*="prompt" i]',
                    'input[type="text"][placeholder*="describe" i]',
                    'input[type="text"][placeholder*="type" i]',
                    '[role="textbox"]',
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
                            document.querySelectorAll('textarea, input[type="text"], [contenteditable="true"], [role="textbox"]').forEach(el => {
                                inputs.push({
                                    tag: el.tagName,
                                    type: el.type || '',
                                    placeholder: el.placeholder || '',
                                    className: (el.className || '').substring(0, 80),
                                    visible: el.offsetParent !== null,
                                    contentEditable: el.contentEditable,
                                    role: el.getAttribute('role'),
                                });
                            });
                            return inputs;
                        }
                    """)
                    print(f"  Could not find prompt input. Available inputs:")
                    for inp in debug_info:
                        print(f"    {json.dumps(inp)}")
                    page.remove_listener("response", on_response)
                    await browser.close()
                    return {"error": "Could not find prompt input"}

                await prompt_input.click()
                await prompt_input.fill(prompt)
                await page.wait_for_timeout(500)

                # Find and click the generate/create button
                generate_btn = None
                for selector in [
                    'button:has-text("Generate")',
                    'button:has-text("Create")',
                    'button:has-text("Buat")',
                    'button:has-text("arrow_forwardBuat")',
                    'button:has-text("arrow_forwardCreate")',
                    'button:has-text("arrow_forwardGenerate")',
                    'button[aria-label*="Generate"]',
                    'button[aria-label*="Create"]',
                    'button[aria-label*="Buat"]',
                    'button[aria-label*="Send"]',
                    'button[aria-label*="Submit"]',
                    'button[data-testid*="generate"]',
                    'button[data-testid*="submit"]',
                    'button[type="submit"]',
                ]:
                    try:
                        btn = page.locator(selector).first
                        if await btn.is_visible(timeout=1000):
                            generate_btn = btn
                            print(f"  Found button: {selector}")
                            break
                    except Exception:
                        continue

                if not generate_btn:
                    # Debug: dump all visible buttons
                    buttons_info = await page.evaluate("""
                        () => {
                            const btns = [];
                            document.querySelectorAll('button').forEach(b => {
                                if (b.offsetParent !== null) {
                                    btns.push({
                                        text: (b.textContent || '').trim().substring(0, 50),
                                        ariaLabel: b.getAttribute('aria-label'),
                                        type: b.type,
                                        disabled: b.disabled,
                                        className: (b.className || '').substring(0, 80),
                                        testId: b.getAttribute('data-testid'),
                                    });
                                }
                            });
                            return btns;
                        }
                    """)
                    print(f"  Could not find generate button. Visible buttons:")
                    for btn_info in buttons_info:
                        print(f"    {json.dumps(btn_info)}")
                    page.remove_listener("response", on_response)
                    await browser.close()
                    return {"error": "Could not find generate button"}

                await generate_btn.click()
                print("  Clicked generate button")

                # Wait for the API response
                for _ in range(30):
                    if result_holder["data"]:
                        break
                    await page.wait_for_timeout(1000)

            finally:
                page.remove_listener("response", on_response)

            await browser.close()

        if result_holder["data"]:
            return result_holder["data"]

        return {"error": "Generate request not captured. Check browser."}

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

    async def get_media_url(self, media_name: str) -> str | None:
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
            return await self._get_media_url_via_cdp(media_name)

        return None

    async def _get_media_url_via_cdp(self, media_name: str) -> str | None:
        """Get media download URL by navigating to redirect endpoint in new tab."""
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(self._cdp_url)
            ctx = browser.contexts[0]
            new_page = await ctx.new_page()
            try:
                redirect_url = (
                    f"https://labs.google/fx/api/trpc/media.getMediaUrlRedirect"
                    f"?name={media_name}"
                )
                resp = await new_page.goto(
                    redirect_url,
                    wait_until="domcontentloaded",
                    timeout=15000,
                )
                final_url = new_page.url
                # Verify it's a GCS signed URL
                if "storage.googleapis.com" in final_url:
                    return final_url
                return None
            except Exception as exc:
                print(f"  CDP URL fetch error: {exc}")
                return None
            finally:
                await new_page.close()
                await browser.close()

    async def download_video(
        self, media_name: str, output_dir: str = "outputs"
    ) -> str | None:
        """Download video by media name."""
        url = await self.get_media_url(media_name)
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
        err = result["error"]
        if isinstance(err, str):
            print(f"Generation failed: {err[:200]}")
        else:
            print(f"Generation failed: {json.dumps(err, indent=2)[:300]}")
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
        await client.download_video(media_name, args.output_dir)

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
                    await client.download_video(up_name, args.output_dir)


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
            err = result["error"]
            if isinstance(err, str):
                print(f"  Generation failed: {err[:200]}")
            else:
                print(f"  Generation failed: {json.dumps(err, indent=2)[:300]}")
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
        seg_path = await client.download_video(media_name, str(output_dir))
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
