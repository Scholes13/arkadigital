"""OpenAI OAuth login flow for Playwright sessions.

Used for Sora web access (sora.com).
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)


class OpenAIOAuthFlow:
    """Playwright-based OpenAI account login.

    Automates: navigate to sora.com → click login → enter email/password →
    capture session cookies/tokens.
    """

    def __init__(self, email: str, password: str) -> None:
        self.email = email
        self.password = password

    async def login(self, page, login_url: str = "https://sora.chatgpt.com/library") -> dict[str, Any]:
        """Perform OpenAI login on the given Playwright page.

        Parameters
        ----------
        page : playwright.async_api.Page
            An open Playwright browser page.
        login_url : str
            The login page URL (defaults to sora.com).

        Returns
        -------
        dict
            Session data with cookies and token info.
        """
        await page.goto(
            login_url,
            wait_until="domcontentloaded",
            timeout=30000,
        )

        # Click Log in button
        login_btn = page.locator(
            'button:has-text("Log in"), '
            'a:has-text("Log in"), '
            'button:has-text("Sign in")'
        ).first
        await login_btn.click()

        # Wait for auth0 / OpenAI login page
        await page.wait_for_url("**/auth/**", timeout=15000)

        # Enter email
        await page.fill('input[name="email"], input[type="email"]', self.email)
        await page.click('button[type="submit"], button:has-text("Continue")')
        await page.wait_for_timeout(2000)

        # Enter password
        await page.fill('input[name="password"], input[type="password"]', self.password)
        await page.click('button[type="submit"], button:has-text("Continue")')
        await page.wait_for_timeout(3000)

        # Wait for redirect back to sora.com
        await page.wait_for_url(
            lambda url: "sora.com" in str(url) or "sora.chatgpt.com" in str(url),
            timeout=30000,
        )

        cookies = await page.context.cookies()
        storage_state = await page.context.storage_state()

        return {
            "cookies": cookies,
            "storage_state": storage_state,
            "logged_in_at": datetime.utcnow().isoformat(),
            "email": self.email,
        }
