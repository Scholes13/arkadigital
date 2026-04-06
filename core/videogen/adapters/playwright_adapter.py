"""Generic Playwright adapter — Layer 2 (OAuth) / Layer 3 (full automation).

Automates provider web UIs via Playwright for video generation when
API access is unavailable or to leverage free-tier / subscription credits.

Each provider has a ``PageObject`` descriptor that encapsulates selectors
and workflow steps.  This is the most fragile layer — selectors break on
UI updates.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from core.videogen.adapters.base import (
    BaseAdapter,
    CreditInfo,
    GenerationRequest,
    GenerationResult,
)
from core.videogen.oauth.base import OAuthSessionManager

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Page-object descriptors per provider
# ---------------------------------------------------------------------------

@dataclass
class PageObject:
    """Describes how to automate a specific provider's web UI."""
    provider: str
    login_url: str
    generate_url: str
    # CSS / text selectors
    prompt_selector: str = 'textarea[placeholder*="prompt" i], textarea[name="prompt"]'
    submit_selector: str = 'button:has-text("Generate"), button[type="submit"]'
    duration_selector: str | None = None
    aspect_ratio_selector: str | None = None
    image_upload_selector: str | None = None
    # Result detection
    video_result_selector: str = 'video source, a[href*=".mp4"]'
    status_processing_text: str = "Generating"
    status_complete_text: str = "Download"
    # Auth type
    oauth_provider: str = "google"  # "google", "openai", "email"
    # Timing
    max_wait_seconds: int = 600
    poll_interval: float = 10.0


# Pre-configured page objects for known providers
PAGE_OBJECTS: dict[str, PageObject] = {
    "pika": PageObject(
        provider="pika",
        login_url="https://pika.art",
        generate_url="https://pika.art/home",
        prompt_selector='textarea[data-testid="prompt-input"], textarea',
        submit_selector='button[data-testid="generate-button"], button:has-text("Generate")',
        oauth_provider="google",
    ),
    "kling": PageObject(
        provider="kling",
        login_url="https://klingai.com/global",
        generate_url="https://klingai.com/global/ai-video/create",
        prompt_selector='textarea.prompt-input, textarea',
        submit_selector='button.generate-btn, button:has-text("Create")',
        oauth_provider="google",
    ),
    "sora": PageObject(
        provider="sora",
        login_url="https://sora.chatgpt.com/library",
        generate_url="https://sora.chatgpt.com/library",
        prompt_selector='textarea, [contenteditable="true"], [role="textbox"]',
        submit_selector='button:has-text("Create video"), button:has-text("Create"), button:has-text("Generate"), button[aria-label="Generate"]',
        oauth_provider="openai",
    ),
    "runway": PageObject(
        provider="runway",
        login_url="https://app.runwayml.com",
        generate_url="https://app.runwayml.com/video-tools/gen-4",
        prompt_selector='textarea[placeholder*="prompt" i], textarea',
        submit_selector='button:has-text("Generate")',
        oauth_provider="google",
    ),
    "luma": PageObject(
        provider="luma",
        login_url="https://dream-machine.lumalabs.ai",
        generate_url="https://dream-machine.lumalabs.ai",
        prompt_selector='textarea, input[type="text"]',
        submit_selector='button:has-text("Generate"), button:has-text("Create")',
        oauth_provider="google",
    ),
    "hailuo": PageObject(
        provider="hailuo",
        login_url="https://hailuoai.video",
        generate_url="https://hailuoai.video/create/image-to-video",
        prompt_selector='textarea, input[type="text"]',
        submit_selector='button:has-text("Create"), button:has-text("Generate")',
        oauth_provider="email",
    ),
    "veo": PageObject(
        provider="veo",
        login_url="https://aistudio.google.com",
        generate_url="https://aistudio.google.com",
        prompt_selector='textarea, input[type="text"]',
        submit_selector='button:has-text("Generate"), button:has-text("Create")',
        oauth_provider="google",
    ),
}


class PlaywrightAdapter(BaseAdapter):
    """Generic Playwright-based adapter for Layer 2 / Layer 3 access.

    Parameters
    ----------
    provider : str
        Provider name (must have a ``PageObject`` in ``PAGE_OBJECTS``).
    session_manager : OAuthSessionManager
        Session manager for cookie/token persistence.
    account_id : str
        Unique identifier for this account (maps to ``videogen_accounts.id``).
    credentials : dict
        Login credentials: ``{"email": "...", "password": "..."}``
    headless : bool
        Run browser in headless mode (default True).
    """

    layer = "playwright"

    def __init__(
        self,
        provider: str,
        session_manager: OAuthSessionManager,
        account_id: str,
        credentials: dict[str, str],
        *,
        headless: bool = True,
    ) -> None:
        if provider not in PAGE_OBJECTS:
            raise ValueError(
                f"Unknown provider '{provider}'. Known: {list(PAGE_OBJECTS)}"
            )
        self.provider = provider
        self._page_object = PAGE_OBJECTS[provider]
        self._session_mgr = session_manager
        self._account_id = account_id
        self._credentials = credentials
        self._headless = headless

    # -- session management --------------------------------------------------

    async def _ensure_session(self, page) -> None:
        """Ensure we have a valid login session; re-login if expired."""
        if not self._session_mgr.is_expired(self._account_id):
            session = self._session_mgr.get_session(self._account_id)
            if session:
                cookies = session.get("cookies") or session.get(
                    "storage_state", {}
                ).get("cookies", [])
                if cookies:
                    await page.context.add_cookies(cookies)
            return

        if not any(
            (
                self._credentials.get("email"),
                self._credentials.get("password"),
            )
        ):
            raise RuntimeError(
                f"No reusable session and no credentials available for {self.provider}/{self._account_id}"
            )

        logger.info(
            "Session expired for %s/%s - re-authenticating",
            self.provider, self._account_id,
        )
        session_data = await self._perform_login(page)
        self._session_mgr.set_session(
            self._account_id,
            session_data,
            ttl_hours=12,
        )

    async def _perform_login(self, page) -> dict[str, Any]:
        """Dispatch to the correct OAuth/login flow."""
        po = self._page_object
        email = self._credentials.get("email", "")
        password = self._credentials.get("password", "")

        if po.oauth_provider == "google":
            from core.videogen.oauth.google_oauth import GoogleOAuthFlow
            flow = GoogleOAuthFlow(email, password)
            return await flow.login(page, po.login_url)
        elif po.oauth_provider == "openai":
            from core.videogen.oauth.openai_oauth import OpenAIOAuthFlow
            flow = OpenAIOAuthFlow(email, password)
            return await flow.login(page, po.login_url)
        else:
            from core.videogen.oauth.email_login import EmailLoginFlow
            flow = EmailLoginFlow(email, password)
            return await flow.login(page, po.login_url)

    def _get_navigation_wait_until(self) -> str:
        if self.provider == "sora":
            return "domcontentloaded"
        return "networkidle"

    def _get_cdp_url(self) -> str | None:
        if self.provider != "sora":
            return None

        candidates = [
            self._credentials.get("cdp_url", ""),
            os.getenv(f"{self.provider.upper()}_PLAYWRIGHT_CDP_URL", ""),
            os.getenv("PLAYWRIGHT_CDP_URL", ""),
        ]
        for candidate in candidates:
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        return None

    # -- BaseAdapter interface -----------------------------------------------

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        """Automate video generation via the provider's web UI."""
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise RuntimeError("playwright is required for Layer 2/3 access")

        po = self._page_object
        async with async_playwright() as p:
            browser = None
            page = None
            owns_browser = False

            try:
                cdp_url = self._get_cdp_url()
                if cdp_url:
                    try:
                        browser = await p.chromium.connect_over_cdp(cdp_url)
                    except Exception as exc:
                        raise RuntimeError(
                            f"Could not connect to CDP browser at {cdp_url} for {self.provider}. "
                            "Start the host browser remote debugging endpoint before running autoplay."
                        ) from exc
                    context = browser.contexts[0] if browser.contexts else await browser.new_context()
                    page = await context.new_page()
                else:
                    browser = await p.chromium.launch(headless=self._headless)
                    context = await browser.new_context()
                    page = await context.new_page()
                    owns_browser = True

                # Ensure we're logged in
                await self._ensure_session(page)

                # Navigate to generation page
                await page.goto(
                    po.generate_url,
                    wait_until=self._get_navigation_wait_until(),
                    timeout=30000,
                )

                # Fill prompt
                prompt_el = page.locator(po.prompt_selector).first
                await prompt_el.fill(request.prompt)

                # Upload image if I2V
                if request.image_url and po.image_upload_selector:
                    upload = page.locator(po.image_upload_selector).first
                    await upload.set_input_files(request.image_url)

                # Click generate
                submit_el = page.locator(po.submit_selector).first
                await submit_el.click()

                # Wait for processing indicator
                await page.wait_for_timeout(3000)

                # Generate a pseudo job_id from timestamp
                job_id = f"pw-{self.provider}-{self._account_id}-{int(datetime.utcnow().timestamp())}"

                return GenerationResult(
                    job_id=job_id,
                    status="processing",
                    raw={"provider": self.provider, "method": "playwright"},
                )
            finally:
                if page is not None:
                    await page.close()
                if browser is not None and owns_browser:
                    await browser.close()

    async def check_credits(self) -> CreditInfo:
        """For Playwright accounts, credits are typically visual-only."""
        return CreditInfo(
            balance=-1,
            unit="generations",
            raw={"note": f"{self.provider} credits only visible in web UI"},
        )

    async def get_status(self, job_id: str) -> GenerationResult:
        """Playwright jobs are fire-and-forget; status tracking is limited."""
        return GenerationResult(
            job_id=job_id,
            status="completed",
            raw={"note": "Playwright jobs complete in-browser"},
        )

    async def download(self, job_id: str, output_path: str) -> str:
        """For Playwright, downloads happen during generation.

        This is a stub — actual download logic would be in generate().
        """
        return output_path

    async def health_check(self) -> bool:
        """Check if we can reach the provider's login page."""
        try:
            import httpx
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(self._page_object.login_url)
                return resp.status_code < 400
        except Exception:
            return False
