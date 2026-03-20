# Google Flow Adapter Integration Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Integrate Google Flow (Veo 3.1 via labs.google) sebagai PRIMARY dan SATU-SATUNYA video generator di Arka. Semua provider lain (Sora, Kling, Runway, dll) di-disable — hanya Flow yang dipakai untuk production.

**Architecture:** Create a `FlowAdapter` yang wrap CDP-based browser automation (untuk recaptcha-gated endpoints) dan direct HTTP (untuk polling/download). Flow menjadi default dan satu-satunya active provider. SceneChainPipeline dipakai untuk multi-segment chained generation. Multi-account rotation dengan 5 Google accounts untuk maximize output (250 video/bulan).

**Tech Stack:** Python, httpx, Playwright (CDP), OpenCV (frame extraction)

**Key Decision:** Flow adalah satu-satunya generator yang sesuai ekspektasi. Provider lain (Sora, Kling, Runway, Fal, PiAPI, WaveSpeed, Hailuo) tetap ada di codebase tapi tidak dipakai. Router di-simplify untuk selalu route ke Flow.

## CRITICAL: Flow UI Automation Notes

**Mode Selection:** Flow defaults ke IMAGE mode saat create project baru (`PINHOLE_PROMPT_BOX_MODE: "TEXT_TO_IMAGE"`). Script HARUS switch ke Video mode sebelum generate. UI combobox text: `"Videocrop_16_9x1"`.

**Generate Endpoints (per mode):**
- Text-to-video: `POST /v1/video:batchAsyncGenerateVideoText`
- Start image only: `POST /v1/video:batchAsyncGenerateVideoStartImage`
- Start+end image: `POST /v1/video:batchAsyncGenerateVideoStartAndEndImage`
- Upsample 1080p: `POST /v1/video:batchAsyncGenerateVideoUpsampleVideo`

**reCAPTCHA:** All generate endpoints require enterprise reCAPTCHA token. Cannot be generated programmatically — must use CDP UI automation (fill prompt + click Buat) so frontend handles reCAPTCHA natively.

**Persistent CDP Connection:** FlowAdapter MUST maintain persistent connection to an open Flow tab. The grecaptcha.enterprise script is loaded by the Flow frontend and only available on the active page.

**UI Automation Flow (correct order):**
1. Navigate to project page
2. Switch mode combobox to "Video" (default is Image!)
3. Set aspect ratio if needed
4. Upload start image if I2V mode (via file input)
5. Fill prompt in `[role="textbox"]` using `type()` not `fill()`
6. Click Buat button
7. Intercept `batchAsyncGenerateVideo*` response from network
8. Poll status via direct HTTP (`batchCheckAsyncVideoGenerationStatus`)
9. Download via CDP new tab redirect (`media.getMediaUrlRedirect`)

**Status Field:** `mediaMetadata.mediaStatus.mediaGenerationStatus` = `MEDIA_GENERATION_STATUS_SUCCESSFUL`

**Capture data:** `flow_api_capture_full.json` contains complete flow.

---

## Task 1: Create FlowAdapter

**Files:**
- Create: `core/videogen/adapters/flow_adapter.py`
- Reference: `core/videogen/adapters/base.py` (BaseAdapter ABC)
- Reference: `scripts/flow_api_client.py` (working Flow client)

**Step 1: Create adapter file with BaseAdapter implementation**

```python
"""Google Flow adapter - Layer 3 (Playwright/CDP).

Uses Google Flow (labs.google/fx) for video generation via Veo 3.1.
Requires Chrome CDP running with an authenticated Google session.

Flow API requires reCAPTCHA tokens for generation, so we use CDP
browser automation for generate requests, and direct HTTP for
polling and download.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
import uuid
from pathlib import Path

import httpx

from core.videogen.adapters.base import (
    BaseAdapter,
    CreditInfo,
    GenerationMode,
    GenerationRequest,
    GenerationResult,
)

logger = logging.getLogger(__name__)

API_BASE = "https://aisandbox-pa.googleapis.com/v1"
TRPC_BASE = "https://labs.google/fx/api/trpc"
API_KEY = "AIzaSyBtrm0o5ab1c-Ec8ZuLcGt3oJAA5VWt3pY"


class FlowAdapter(BaseAdapter):
    """Google Flow adapter via CDP + direct HTTP hybrid."""

    provider = "flow"
    layer = "playwright"

    def __init__(
        self,
        cdp_url: str = "http://127.0.0.1:9444",
        access_token: str | None = None,
        *,
        timeout: float = 120.0,
    ) -> None:
        self.cdp_url = cdp_url
        self._access_token = access_token
        self._timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def _ensure_client(self) -> httpx.AsyncClient:
        if not self._access_token:
            await self._refresh_token()
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self._timeout,
                headers={
                    "Authorization": f"Bearer {self._access_token}",
                    "Content-Type": "application/json",
                    "Referer": "https://labs.google/",
                    "Origin": "https://labs.google",
                },
            )
        return self._client

    async def _refresh_token(self) -> None:
        """Extract access token from Flow browser session via CDP."""
        from playwright.async_api import async_playwright
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(self.cdp_url)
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
                self._access_token = data.get("access_token", "")
            finally:
                await new_page.close()
                await browser.close()

    # -- BaseAdapter interface --

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        """Generate video via Flow CDP UI automation."""
        # 1. Create project via CDP
        project_id = await self._create_project_cdp()

        # 2. Generate based on mode
        if request.mode == GenerationMode.I2V and request.image_url:
            result = await self._generate_i2v_cdp(
                request, project_id
            )
        else:
            result = await self._generate_t2v_cdp(
                request, project_id
            )

        if "error" in result:
            return GenerationResult(
                job_id="",
                status="failed",
                error=str(result["error"]),
            )

        operations = result.get("operations", [])
        if not operations:
            return GenerationResult(job_id="", status="failed", error="No operations")

        media_name = operations[0]["operation"]["name"]
        remaining = result.get("remainingCredits", 0)

        return GenerationResult(
            job_id=media_name,
            status="pending",
            raw={"project_id": project_id, "remaining_credits": remaining},
        )

    async def check_credits(self) -> CreditInfo:
        client = await self._ensure_client()
        resp = await client.get(f"{API_BASE}/credits?key={API_KEY}")
        resp.raise_for_status()
        data = resp.json()
        return CreditInfo(
            balance=float(data.get("credits", 0)),
            unit="credits",
            raw=data,
        )

    async def get_status(self, job_id: str, **kw) -> GenerationResult:
        client = await self._ensure_client()
        project_id = kw.get("project_id", "")
        resp = await client.post(
            f"{API_BASE}/video:batchCheckAsyncVideoGenerationStatus",
            json={"media": [{"name": job_id, "projectId": project_id}]},
        )
        resp.raise_for_status()
        data = resp.json()
        media_list = data.get("media", [])
        if not media_list:
            return GenerationResult(job_id=job_id, status="pending")

        media = media_list[0]
        gen_status = (
            media.get("mediaMetadata", {})
            .get("mediaStatus", {})
            .get("mediaGenerationStatus", "PENDING")
        )

        if "SUCCESSFUL" in gen_status:
            return GenerationResult(job_id=job_id, status="completed", raw=data)
        if "FAILED" in gen_status:
            return GenerationResult(job_id=job_id, status="failed", raw=data)
        return GenerationResult(job_id=job_id, status="processing", raw=data)

    async def download(self, job_id: str, dest: str | Path, **kw) -> Path:
        """Download video via CDP redirect to signed GCS URL."""
        from playwright.async_api import async_playwright
        async with async_playwright() as p:
            browser = await p.chromium.connect_over_cdp(self.cdp_url)
            ctx = browser.contexts[0]
            new_page = await ctx.new_page()
            try:
                redirect_url = (
                    f"https://labs.google/fx/api/trpc/media.getMediaUrlRedirect"
                    f"?name={job_id}"
                )
                await new_page.goto(redirect_url, wait_until="domcontentloaded", timeout=15000)
                video_url = new_page.url
            finally:
                await new_page.close()
                await browser.close()

        if "storage.googleapis.com" not in video_url:
            raise RuntimeError(f"Failed to get download URL for {job_id}")

        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        async with httpx.AsyncClient(timeout=120) as dl:
            resp = await dl.get(video_url)
            resp.raise_for_status()
            dest.write_bytes(resp.content)
        return dest

    async def cancel(self, job_id: str) -> bool:
        return False  # Flow has no cancel API

    async def health_check(self) -> bool:
        try:
            info = await self.check_credits()
            return info.balance > 0
        except Exception:
            return False

    # -- Internal CDP methods --
    # (See scripts/flow_api_client.py for full implementation)
    # These methods use Playwright CDP to:
    # - _create_project_cdp(): create project via browser TRPC
    # - _generate_t2v_cdp(): fill prompt + click generate + intercept response
    # - _generate_i2v_cdp(): upload image + fill prompt + click generate
    # Implementation follows same pattern as flow_api_client.py
```

**Step 2: Write test**

```bash
pytest tests/core/videogen/test_flow_adapter.py -v
```

**Step 3: Commit**

```bash
git add core/videogen/adapters/flow_adapter.py tests/core/videogen/test_flow_adapter.py
git commit -m "feat(videogen): add Google Flow adapter with CDP hybrid approach"
```

---

## Task 2: Register Flow in ModelsRegistry

**Files:**
- Modify: `core/videogen/models_registry.py` (add Flow model entry to _DEFAULTS)

**Step 1: Add Flow model to _DEFAULTS list**

Add after the existing Veo entry:

```python
# --- Google Flow (Veo 3.1 via labs.google) ---
ModelInfo(
    provider="flow",
    model_name="flow_veo_3.1",
    supported_modes=["t2v", "i2v"],
    max_duration=8,
    max_resolution="1080p",
    quality_score=9,
    cost_per_second=0.0,  # credit-based: 20 credits per video
    best_for=["cinematic", "realistic", "timelapse", "nature"],
    access_layers=["playwright"],
    web_url="https://labs.google/fx/id/tools/flow",
    oauth_provider="google",
),
```

**Step 2: Commit**

```bash
git add core/videogen/models_registry.py
git commit -m "feat(videogen): register Flow Veo 3.1 in models registry"
```

---

## Task 3: Register Flow in AccountPool

**Files:**
- Modify: `core/videogen/account_pool.py` (add FlowAdapter to DIRECT_ADAPTERS)

**Step 1: Add import and mapping**

```python
from core.videogen.adapters.flow_adapter import FlowAdapter

DIRECT_ADAPTERS = {
    "runway": RunwayAdapter,
    "sora": SoraAdapter,
    "veo": VeoAdapter,
    "hailuo": HailuoAdapter,
    "flow": FlowAdapter,  # <-- add
}
```

**Step 2: Update _build_adapter() if needed**

FlowAdapter needs `cdp_url` instead of `api_key`. Update the adapter instantiation logic to pass `cdp_url` from account config when provider is "flow".

**Step 3: Commit**

```bash
git add core/videogen/account_pool.py
git commit -m "feat(videogen): register Flow adapter in account pool"
```

---

## Task 4: Add Flow Account Management Script

**Files:**
- Create: `scripts/start_chrome_cdp_flow.ps1`
- Create: `scripts/add_flow_account.ps1`
- Create: `scripts/export_flow_session.py`

**Step 1: Chrome CDP launcher for Flow (port 9444)**

```powershell
# start_chrome_cdp_flow.ps1
$cdpPort = 9444
$userDataDir = "$env:LOCALAPPDATA\arka\flow-cdp-profile"
$startUrl = "https://labs.google/fx/id/tools/flow"
# ... same pattern as start_chrome_cdp_sora_dedicated.ps1
```

**Step 2: Account registration script**

```powershell
# add_flow_account.ps1
# Registers a Flow account via the Arka API
# POST /api/videogen/accounts with provider=flow, access_layer=playwright
```

**Step 3: Session export script**

```python
# export_flow_session.py
# Same pattern as export_sora_session.py but for labs.google domain
```

**Step 4: Commit**

```bash
git add scripts/start_chrome_cdp_flow.ps1 scripts/add_flow_account.ps1 scripts/export_flow_session.py
git commit -m "feat(scripts): add Flow account management scripts"
```

---

## Task 5: Verify SceneChainPipeline Compatibility

**Files:**
- Review: `core/videogen/scene_chain.py`
- Possibly modify: `SceneChainPipeline.generate_chained()`

**Step 1: Verify Flow adapter works with SceneChainPipeline**

SceneChainPipeline already implements the exact workflow:
- Segment 1: T2V via `router.generate(mode=T2V)`
- Segment 2+: I2V via `router.generate(mode=I2V, image_url=last_frame)`
- Uses `VideoEditor.extract_frame()` for last frame extraction

Verify that:
1. FlowAdapter.generate() handles both T2V and I2V modes
2. FlowAdapter.download() returns a Path that VideoEditor can process
3. FlowAdapter.get_status() returns correct status strings

**Step 2: Add integration test**

```python
# tests/core/videogen/test_scene_chain_flow.py
async def test_scene_chain_with_flow_adapter():
    """Verify SceneChainPipeline works with FlowAdapter."""
    # Mock FlowAdapter, verify T2V -> extract frame -> I2V flow
```

**Step 3: Commit**

```bash
git add tests/core/videogen/test_scene_chain_flow.py
git commit -m "test(videogen): verify scene chain compatibility with Flow adapter"
```

---

## Task 6: Multi-Account Support (5 Google Accounts)

**Files:**
- Modify: `core/videogen/adapters/flow_adapter.py` (add account rotation)
- Modify: `scripts/flow_api_client.py` (add account pool to chain command)

**Step 1: Design account rotation**

Each Google account = separate Chrome CDP profile on different port:
- Account 1: port 9444, profile flow-cdp-profile-1
- Account 2: port 9445, profile flow-cdp-profile-2
- Account 3: port 9446, profile flow-cdp-profile-3
- Account 4: port 9447, profile flow-cdp-profile-4
- Account 5: port 9448, profile flow-cdp-profile-5

AccountPool tracks credits per account. When account depleted (credits < 20), mark as depleted and rotate to next.

**Step 2: Update FlowAdapter to accept account config**

```python
class FlowAdapter(BaseAdapter):
    def __init__(self, cdp_url: str, account_id: str, ...):
        # Each account has its own CDP port and profile
```

**Step 3: Commit**

```bash
git add core/videogen/adapters/flow_adapter.py
git commit -m "feat(videogen): add multi-account rotation for Flow adapter"
```

---

## Task 7: End-to-End Integration Test

**Step 1: Manual integration test**

```powershell
# 1. Start Chrome CDP for Flow
powershell -ExecutionPolicy Bypass -File scripts\start_chrome_cdp_flow.ps1

# 2. Register account via API
# POST /api/videogen/accounts
# { provider: "flow", access_layer: "playwright", credentials: { cdp_url: "http://127.0.0.1:9444" } }

# 3. Test via SceneChainPipeline
python -c "
from core.videogen.scene_chain import SceneChainPipeline
from core.videogen.router import VideoGenRouter
# ... setup and run chained generation
"
```

**Step 2: Verify full pipeline**

- Credits check works
- T2V generation works
- I2V generation with last frame works
- Status polling detects completion
- Download produces valid MP4
- Scene chain produces concatenated video

---

## Execution Order

1. Task 1: FlowAdapter (core implementation)
2. Task 2: ModelsRegistry (register model)
3. Task 3: AccountPool (wire adapter)
4. Task 4: Scripts (account management)
5. Task 5: SceneChain compatibility
6. Task 6: Multi-account rotation
7. Task 7: E2E integration test

**Estimated effort:** 4-6 hours for full implementation + testing.
