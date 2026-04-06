from __future__ import annotations

from datetime import datetime

import pytest


class _FakeContext:
    async def cookies(self):
        return [{"name": "sid", "value": "cookie"}]

    async def storage_state(self):
        return {"cookies": [{"name": "sid", "value": "cookie"}]}


class _FakeLocator:
    def __init__(self):
        self.first = self

    async def click(self):
        return None


class _FakePage:
    def __init__(self):
        self.goto_calls = []
        self.fill_calls = []
        self.click_calls = []
        self.wait_for_url_calls = []
        self.context = _FakeContext()

    async def goto(self, url, **kwargs):
        self.goto_calls.append((url, kwargs))

    def locator(self, selector):
        return _FakeLocator()

    async def wait_for_url(self, pattern, timeout=None):
        self.wait_for_url_calls.append((pattern, timeout))

    async def fill(self, selector, value):
        self.fill_calls.append((selector, value))

    async def click(self, selector):
        self.click_calls.append(selector)

    async def wait_for_timeout(self, timeout_ms):
        return None


@pytest.mark.asyncio
async def test_openai_oauth_login_uses_domcontentloaded_navigation():
    from core.videogen.oauth.openai_oauth import OpenAIOAuthFlow

    page = _FakePage()
    flow = OpenAIOAuthFlow("user@example.com", "secret")

    result = await flow.login(page, "https://sora.chatgpt.com/library")

    assert page.goto_calls == [
        ("https://sora.chatgpt.com/library", {"wait_until": "domcontentloaded", "timeout": 30000})
    ]
    assert page.wait_for_url_calls[0] == ("**/auth/**", 15000)
    wait_target, wait_timeout = page.wait_for_url_calls[1]
    assert callable(wait_target)
    assert wait_timeout == 30000
    assert wait_target("https://sora.chatgpt.com/library") is True
    assert result["cookies"] == [{"name": "sid", "value": "cookie"}]
    assert result["storage_state"]["cookies"][0]["name"] == "sid"
