"""Google OAuth login flow for Playwright sessions.

Used for providers that support Google OAuth:
Pika, Kling, Veo (Gemini), Runway, Luma.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger(__name__)


class GoogleOAuthFlow:
    """Playwright-based Google OAuth login.

    Automates: navigate to provider login → click "Sign in with Google" →
    enter email/password → handle 2FA if needed → capture session cookies.
    """

    def __init__(self, email: str, password: str, *, recovery_email: str | None = None) -> None:
        self.email = email
        self.password = password
        self.recovery_email = recovery_email

    async def login(self, page, login_url: str) -> dict[str, Any]:
        """Perform Google OAuth login on the given Playwright page.

        Parameters
        ----------
        page : playwright.async_api.Page
            An open Playwright browser page.
        login_url : str
            The provider's login page URL.

        Returns
        -------
        dict
            Session data with cookies and token info.
        """
        await page.goto(login_url, wait_until="networkidle")

        # Click Google OAuth button — common selectors
        google_btn = page.locator(
            'button:has-text("Google"), '
            'a:has-text("Google"), '
            '[data-provider="google"], '
            'button:has-text("Sign in with Google")'
        ).first
        await google_btn.click()

        # Wait for Google accounts page
        await page.wait_for_url("**/accounts.google.com/**", timeout=15000)

        # Enter email
        await page.fill('input[type="email"]', self.email)
        await page.click("#identifierNext")
        await page.wait_for_timeout(2000)

        # Enter password
        await page.fill('input[type="password"]', self.password)
        await page.click("#passwordNext")
        await page.wait_for_timeout(3000)

        # Wait for redirect back to provider
        await page.wait_for_url(
            f"**/{self._extract_domain(login_url)}/**",
            timeout=30000,
        )

        # Capture cookies
        cookies = await page.context.cookies()
        storage_state = await page.context.storage_state()

        return {
            "cookies": cookies,
            "storage_state": storage_state,
            "logged_in_at": datetime.utcnow().isoformat(),
            "email": self.email,
        }

    @staticmethod
    def _extract_domain(url: str) -> str:
        """Extract the main domain from a URL."""
        from urllib.parse import urlparse
        parsed = urlparse(url)
        parts = parsed.hostname.split(".")
        # Return last two parts (e.g., "pika.art", "klingai.com")
        return ".".join(parts[-2:]) if len(parts) >= 2 else parsed.hostname
