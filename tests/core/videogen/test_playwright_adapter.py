"""Tests for Playwright adapter and OAuth session management."""

import pytest
from datetime import datetime, timedelta

from core.videogen.oauth.base import OAuthSessionManager
from core.videogen.adapters.playwright_adapter import (
    PlaywrightAdapter,
    PageObject,
    PAGE_OBJECTS,
)
from core.videogen.adapters.base import CreditInfo, GenerationRequest


# ===================================================================
# OAuthSessionManager
# ===================================================================

class TestOAuthSessionManager:
    def setup_method(self):
        self.mgr = OAuthSessionManager()

    def test_set_and_get_session(self):
        self.mgr.set_session(
            "acc_1",
            {"cookie": "abc"},
            expires_at=datetime.utcnow() + timedelta(hours=24),
        )
        session = self.mgr.get_session("acc_1")
        assert session is not None
        assert session["cookie"] == "abc"

    def test_get_session_nonexistent(self):
        assert self.mgr.get_session("missing") is None

    def test_is_expired_true(self):
        self.mgr.set_session(
            "acc_1",
            {"cookie": "abc"},
            expires_at=datetime.utcnow() - timedelta(hours=1),
        )
        assert self.mgr.is_expired("acc_1") is True

    def test_is_expired_false(self):
        self.mgr.set_session(
            "acc_2",
            {"cookie": "xyz"},
            expires_at=datetime.utcnow() + timedelta(hours=24),
        )
        assert self.mgr.is_expired("acc_2") is False

    def test_is_expired_nonexistent(self):
        assert self.mgr.is_expired("missing") is True

    def test_remove_session(self):
        self.mgr.set_session("acc_1", {"cookie": "abc"}, ttl_hours=24)
        self.mgr.remove_session("acc_1")
        assert self.mgr.get_session("acc_1") is None

    def test_remove_nonexistent(self):
        # Should not raise
        self.mgr.remove_session("missing")

    def test_get_expiry(self):
        exp = datetime.utcnow() + timedelta(hours=10)
        self.mgr.set_session("acc_1", {"cookie": "abc"}, expires_at=exp)
        result = self.mgr.get_expiry("acc_1")
        assert result == exp

    def test_get_expiry_nonexistent(self):
        assert self.mgr.get_expiry("missing") is None

    def test_list_sessions(self):
        self.mgr.set_session("acc_1", {}, ttl_hours=1)
        self.mgr.set_session("acc_2", {}, ttl_hours=1)
        assert sorted(self.mgr.list_sessions()) == ["acc_1", "acc_2"]

    def test_list_expired(self):
        self.mgr.set_session(
            "fresh", {}, expires_at=datetime.utcnow() + timedelta(hours=1)
        )
        self.mgr.set_session(
            "stale", {}, expires_at=datetime.utcnow() - timedelta(hours=1)
        )
        expired = self.mgr.list_expired()
        assert "stale" in expired
        assert "fresh" not in expired

    def test_clear_all(self):
        self.mgr.set_session("a", {}, ttl_hours=1)
        self.mgr.set_session("b", {}, ttl_hours=1)
        self.mgr.clear_all()
        assert self.mgr.list_sessions() == []

    def test_default_ttl(self):
        self.mgr.set_session("acc_1", {"key": "val"}, ttl_hours=48)
        assert self.mgr.is_expired("acc_1") is False
        expiry = self.mgr.get_expiry("acc_1")
        assert expiry > datetime.utcnow() + timedelta(hours=47)


# ===================================================================
# PageObject
# ===================================================================

class TestPageObject:
    def test_default_values(self):
        po = PageObject(
            provider="test",
            login_url="https://test.com/login",
            generate_url="https://test.com/generate",
        )
        assert po.provider == "test"
        assert po.oauth_provider == "google"
        assert po.max_wait_seconds == 600

    def test_all_known_providers_have_page_objects(self):
        expected = {"pika", "kling", "sora", "runway", "luma", "hailuo", "veo"}
        assert expected.issubset(set(PAGE_OBJECTS.keys()))

    def test_page_objects_have_urls(self):
        for name, po in PAGE_OBJECTS.items():
            assert po.login_url.startswith("https://"), f"{name} missing login_url"
            assert po.generate_url.startswith("https://"), f"{name} missing generate_url"

    def test_sora_page_object_matches_chatgpt_library_flow(self):
        po = PAGE_OBJECTS["sora"]
        assert po.login_url == "https://sora.chatgpt.com/library"
        assert po.generate_url == "https://sora.chatgpt.com/library"
        assert "Create video" in po.submit_selector


# ===================================================================
# PlaywrightAdapter
# ===================================================================

class TestPlaywrightAdapterInit:
    def test_valid_provider(self):
        mgr = OAuthSessionManager()
        adapter = PlaywrightAdapter(
            provider="pika",
            session_manager=mgr,
            account_id="acc_1",
            credentials={"email": "test@test.com", "password": "pass"},
        )
        assert adapter.provider == "pika"
        assert adapter.layer == "playwright"

    def test_invalid_provider_raises(self):
        mgr = OAuthSessionManager()
        with pytest.raises(ValueError, match="Unknown provider"):
            PlaywrightAdapter(
                provider="nonexistent",
                session_manager=mgr,
                account_id="acc_1",
                credentials={"email": "x", "password": "x"},
            )

    def test_all_providers_instantiable(self):
        mgr = OAuthSessionManager()
        for provider in PAGE_OBJECTS:
            adapter = PlaywrightAdapter(
                provider=provider,
                session_manager=mgr,
                account_id=f"test-{provider}",
                credentials={"email": "test@test.com", "password": "pass"},
            )
            assert adapter.provider == provider


class TestPlaywrightAdapterCheckCredits:
    @pytest.mark.asyncio
    async def test_returns_synthetic(self):
        mgr = OAuthSessionManager()
        adapter = PlaywrightAdapter(
            provider="pika",
            session_manager=mgr,
            account_id="acc_1",
            credentials={"email": "x", "password": "x"},
        )
        info = await adapter.check_credits()
        assert isinstance(info, CreditInfo)
        assert info.unit == "generations"
        assert info.balance == -1


class TestPlaywrightAdapterGetStatus:
    @pytest.mark.asyncio
    async def test_returns_completed(self):
        mgr = OAuthSessionManager()
        adapter = PlaywrightAdapter(
            provider="kling",
            session_manager=mgr,
            account_id="acc_1",
            credentials={"email": "x", "password": "x"},
        )
        result = await adapter.get_status("pw-kling-acc_1-12345")
        assert result.status == "completed"
        assert result.job_id == "pw-kling-acc_1-12345"


class _FakeContext:
    def __init__(self):
        self.cookies_added = []

    async def add_cookies(self, cookies):
        self.cookies_added.extend(cookies)


class _FakePage:
    def __init__(self):
        self.context = _FakeContext()


class TestPlaywrightAdapterSessionReuse:
    @pytest.mark.asyncio
    async def test_ensure_session_reuses_existing_cookies_without_login(self):
        mgr = OAuthSessionManager()
        mgr.set_session(
            "acc_1",
            {"cookies": [{"name": "sid", "value": "cookie"}]},
            expires_at=datetime.utcnow() + timedelta(hours=2),
        )
        adapter = PlaywrightAdapter(
            provider="sora",
            session_manager=mgr,
            account_id="acc_1",
            credentials={"email": "", "password": ""},
        )
        page = _FakePage()

        await adapter._ensure_session(page)

        assert page.context.cookies_added == [{"name": "sid", "value": "cookie"}]

    @pytest.mark.asyncio
    async def test_ensure_session_raises_when_login_is_needed_but_credentials_missing(self):
        mgr = OAuthSessionManager()
        adapter = PlaywrightAdapter(
            provider="sora",
            session_manager=mgr,
            account_id="acc_1",
            credentials={"email": "", "password": ""},
        )
        page = _FakePage()

        with pytest.raises(RuntimeError, match="No reusable session and no credentials available"):
            await adapter._ensure_session(page)


class TestPlaywrightAdapterNavigationMode:
    def test_sora_uses_domcontentloaded_for_generate_page(self):
        mgr = OAuthSessionManager()
        adapter = PlaywrightAdapter(
            provider="sora",
            session_manager=mgr,
            account_id="acc_1",
            credentials={"email": "", "password": ""},
        )

        assert adapter._get_navigation_wait_until() == "domcontentloaded"

    def test_non_sora_uses_networkidle_for_generate_page(self):
        mgr = OAuthSessionManager()
        adapter = PlaywrightAdapter(
            provider="kling",
            session_manager=mgr,
            account_id="acc_1",
            credentials={"email": "", "password": ""},
        )

        assert adapter._get_navigation_wait_until() == "networkidle"


class TestPlaywrightAdapterCdpResolution:
    def test_sora_prefers_env_cdp_url(self, monkeypatch):
        monkeypatch.setenv("PLAYWRIGHT_CDP_URL", "http://127.0.0.1:9222")
        mgr = OAuthSessionManager()
        adapter = PlaywrightAdapter(
            provider="sora",
            session_manager=mgr,
            account_id="acc_1",
            credentials={"email": "", "password": ""},
        )

        assert adapter._get_cdp_url() == "http://127.0.0.1:9222"

    def test_non_sora_does_not_use_global_cdp_url(self, monkeypatch):
        monkeypatch.setenv("PLAYWRIGHT_CDP_URL", "http://127.0.0.1:9222")
        mgr = OAuthSessionManager()
        adapter = PlaywrightAdapter(
            provider="kling",
            session_manager=mgr,
            account_id="acc_1",
            credentials={"email": "", "password": ""},
        )

        assert adapter._get_cdp_url() is None
