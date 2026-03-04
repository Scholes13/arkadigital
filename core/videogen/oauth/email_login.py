"""Email/password login flow for Playwright sessions.

Used for providers that only support email-based login:
Hailuo, some Runway/Luma accounts.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)


class EmailLoginFlow:
    """Playwright-based email + password login.

    A generic flow that works with providers using standard
    email/password forms.
    """

    def __init__(self, email: str, password: str) -> None:
        self.email = email
        self.password = password

    async def login(self, page, login_url: str) -> dict[str, Any]:
        """Perform email/password login on the given Playwright page.

        Parameters
        ----------
        page : playwright.async_api.Page
            An open Playwright browser page.
        login_url : str
            The provider's login page URL.

        Returns
        -------
        dict
            Session data with cookies and storage state.
        """
        await page.goto(login_url, wait_until="networkidle")

        # Find and fill email field
        email_input = page.locator(
            'input[type="email"], '
            'input[name="email"], '
            'input[placeholder*="email" i], '
            'input[placeholder*="Email"]'
        ).first
        await email_input.fill(self.email)

        # Find and fill password field
        password_input = page.locator(
            'input[type="password"], '
            'input[name="password"]'
        ).first
        await password_input.fill(self.password)

        # Submit form
        submit_btn = page.locator(
            'button[type="submit"], '
            'button:has-text("Log in"), '
            'button:has-text("Sign in"), '
            'button:has-text("Login")'
        ).first
        await submit_btn.click()

        # Wait for navigation after login
        await page.wait_for_timeout(5000)

        cookies = await page.context.cookies()
        storage_state = await page.context.storage_state()

        return {
            "cookies": cookies,
            "storage_state": storage_state,
            "logged_in_at": datetime.utcnow().isoformat(),
            "email": self.email,
        }
