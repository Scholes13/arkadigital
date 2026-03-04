"""Tests for OAuth providers (Antigravity + Codex)."""

import json
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from core.agent.oauth_providers import (
    ANTIGRAVITY_MODEL_MAPPINGS,
    CODEX_MODEL_MAPPINGS,
    AccountStorage,
    AntigravityAuth,
    AntigravityQuotaExhausted,
    AntigravityQuotaTracker,
    CodexAuth,
    _decode_jwt_payload,
    _parse_antigravity_response,
    _parse_codex_response,
    generate_pkce,
    get_available_providers,
    get_quota_tracker,
    is_antigravity_available,
    is_codex_available,
    load_antigravity_auth,
    load_codex_auth,
)


# ---------------------------------------------------------------------------
# PKCE
# ---------------------------------------------------------------------------


class TestPKCE:
    def test_generate_pkce_returns_pair(self):
        verifier, challenge = generate_pkce()
        assert isinstance(verifier, str)
        assert isinstance(challenge, str)
        assert len(verifier) > 20
        assert len(challenge) > 20

    def test_generate_pkce_unique(self):
        v1, c1 = generate_pkce()
        v2, c2 = generate_pkce()
        assert v1 != v2
        assert c1 != c2


# ---------------------------------------------------------------------------
# AntigravityAuth
# ---------------------------------------------------------------------------


class TestAntigravityAuth:
    def test_is_expired_true(self):
        auth = AntigravityAuth(
            access_token="tok",
            refresh_token="ref",
            expires_at=time.time() - 100,
        )
        assert auth.is_expired() is True

    def test_is_expired_false(self):
        auth = AntigravityAuth(
            access_token="tok",
            refresh_token="ref",
            expires_at=time.time() + 3600,
        )
        assert auth.is_expired() is False

    def test_is_expired_with_buffer(self):
        auth = AntigravityAuth(
            access_token="tok",
            refresh_token="ref",
            expires_at=time.time() + 30,  # Less than default buffer (60s)
        )
        assert auth.is_expired(buffer_seconds=60) is True
        assert auth.is_expired(buffer_seconds=10) is False

    def test_to_dict(self):
        auth = AntigravityAuth(
            access_token="tok",
            refresh_token="ref",
            expires_at=1000.0,
            email="test@example.com",
            project_id="proj-123",
        )
        d = auth.to_dict()
        assert d["access_token"] == "tok"
        assert d["refresh_token"] == "ref"
        assert d["expires_at"] == 1000.0
        assert d["email"] == "test@example.com"
        assert d["project_id"] == "proj-123"

    def test_from_dict(self):
        data = {
            "access_token": "at",
            "refresh_token": "rt",
            "expires_at": 2000.0,
            "email": "a@b.com",
            "project_id": "p1",
        }
        auth = AntigravityAuth.from_dict(data)
        assert auth.access_token == "at"
        assert auth.refresh_token == "rt"
        assert auth.expires_at == 2000.0
        assert auth.email == "a@b.com"

    def test_from_dict_defaults(self):
        auth = AntigravityAuth.from_dict({})
        assert auth.access_token == ""
        assert auth.refresh_token == ""
        assert auth.expires_at == 0
        assert auth.email is None


# ---------------------------------------------------------------------------
# CodexAuth
# ---------------------------------------------------------------------------


class TestCodexAuth:
    def test_is_expired_true(self):
        auth = CodexAuth(
            access_token="tok",
            refresh_token="ref",
            expires_at=time.time() - 100,
        )
        assert auth.is_expired() is True

    def test_is_expired_false(self):
        auth = CodexAuth(
            access_token="tok",
            refresh_token="ref",
            expires_at=time.time() + 3600,
        )
        assert auth.is_expired() is False

    def test_to_dict(self):
        auth = CodexAuth(
            access_token="tok",
            refresh_token="ref",
            expires_at=1000.0,
            account_id="acc-123",
            email="test@example.com",
        )
        d = auth.to_dict()
        assert d["access_token"] == "tok"
        assert d["account_id"] == "acc-123"
        assert d["email"] == "test@example.com"

    def test_from_dict(self):
        data = {
            "access_token": "at",
            "refresh_token": "rt",
            "expires_at": 2000.0,
            "account_id": "acc-1",
            "email": "a@b.com",
        }
        auth = CodexAuth.from_dict(data)
        assert auth.account_id == "acc-1"
        assert auth.email == "a@b.com"

    def test_from_dict_defaults(self):
        auth = CodexAuth.from_dict({})
        assert auth.access_token == ""
        assert auth.account_id is None


# ---------------------------------------------------------------------------
# AccountStorage
# ---------------------------------------------------------------------------


class TestAccountStorage:
    def test_get_active_account(self):
        storage = AccountStorage(
            accounts=[{"email": "a@b.com"}, {"email": "c@d.com"}],
            active_index=1,
        )
        assert storage.get_active_account()["email"] == "c@d.com"

    def test_get_active_account_default(self):
        storage = AccountStorage(
            accounts=[{"email": "a@b.com"}],
            active_index=0,
        )
        assert storage.get_active_account()["email"] == "a@b.com"

    def test_get_active_account_empty(self):
        storage = AccountStorage(accounts=[], active_index=0)
        assert storage.get_active_account() is None

    def test_get_active_account_out_of_range(self):
        storage = AccountStorage(
            accounts=[{"email": "first@test.com"}],
            active_index=99,
        )
        # Falls back to first account
        assert storage.get_active_account()["email"] == "first@test.com"


# ---------------------------------------------------------------------------
# JWT decode
# ---------------------------------------------------------------------------


class TestJWTDecode:
    def test_decode_valid_jwt(self):
        # Build a minimal JWT: header.payload.signature
        header = base64_encode({"alg": "HS256", "typ": "JWT"})
        payload = base64_encode({"email": "test@example.com", "sub": "123"})
        token = f"{header}.{payload}.fakesig"

        result = _decode_jwt_payload(token)
        assert result is not None
        assert result["email"] == "test@example.com"

    def test_decode_invalid_jwt(self):
        assert _decode_jwt_payload("not-a-jwt") is None

    def test_decode_empty(self):
        assert _decode_jwt_payload("") is None

    def test_decode_malformed(self):
        assert _decode_jwt_payload("a.b") is None  # Only 2 parts


def base64_encode(data: dict) -> str:
    """Helper to base64url-encode a dict as JSON."""
    import base64

    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


# ---------------------------------------------------------------------------
# Model mappings
# ---------------------------------------------------------------------------


class TestModelMappings:
    def test_antigravity_gemini_mapping(self):
        assert ANTIGRAVITY_MODEL_MAPPINGS["antigravity-gemini-3-flash"] == "gemini-3-flash"

    def test_antigravity_claude_mapping(self):
        assert ANTIGRAVITY_MODEL_MAPPINGS["antigravity-claude-sonnet-4-6"] == "claude-sonnet-4-6"

    def test_antigravity_backward_compat(self):
        assert ANTIGRAVITY_MODEL_MAPPINGS["antigravity-claude-sonnet-4-5"] == "claude-sonnet-4-6"

    def test_codex_model_mapping(self):
        assert CODEX_MODEL_MAPPINGS["gpt-5.3-codex"] == "gpt-5.3-codex"
        assert CODEX_MODEL_MAPPINGS["codex-mini-latest"] == "codex-mini-latest"

    def test_codex_has_expected_models(self):
        assert "gpt-5.2-codex" in CODEX_MODEL_MAPPINGS
        assert "gpt-5.1-codex" in CODEX_MODEL_MAPPINGS
        assert "gpt-5-codex" in CODEX_MODEL_MAPPINGS


# ---------------------------------------------------------------------------
# Response parsing
# ---------------------------------------------------------------------------


class TestAntigravityResponseParsing:
    def test_parse_gemini_response(self):
        data = {
            "candidates": [
                {
                    "content": {
                        "parts": [{"text": "Hello from Gemini 3!"}],
                        "role": "model",
                    }
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 10,
                "candidatesTokenCount": 20,
                "totalTokenCount": 30,
            },
        }
        result = _parse_antigravity_response(data, "antigravity-gemini-3-flash")
        assert result["choices"][0]["message"]["content"] == "Hello from Gemini 3!"
        assert result["usage"]["total_tokens"] == 30
        assert result["model"] == "antigravity-gemini-3-flash"

    def test_parse_empty_response(self):
        result = _parse_antigravity_response({}, "model")
        assert result["choices"][0]["message"]["content"] == ""
        assert result["usage"]["total_tokens"] == 0

    def test_parse_no_candidates(self):
        result = _parse_antigravity_response({"candidates": []}, "model")
        assert result["choices"][0]["message"]["content"] == ""


class TestCodexResponseParsing:
    def test_parse_codex_response(self):
        data = {
            "id": "resp_123",
            "output": [
                {
                    "type": "message",
                    "content": [
                        {"type": "output_text", "text": "Hello from Codex!"},
                    ],
                }
            ],
            "usage": {
                "input_tokens": 15,
                "output_tokens": 25,
            },
        }
        result = _parse_codex_response(data, "gpt-5.2-codex")
        assert result["choices"][0]["message"]["content"] == "Hello from Codex!"
        assert result["usage"]["prompt_tokens"] == 15
        assert result["usage"]["completion_tokens"] == 25
        assert result["usage"]["total_tokens"] == 40

    def test_parse_empty_output(self):
        result = _parse_codex_response({"output": []}, "model")
        assert result["choices"][0]["message"]["content"] == ""

    def test_parse_multiple_text_parts(self):
        data = {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {"type": "output_text", "text": "Part 1. "},
                        {"type": "output_text", "text": "Part 2."},
                    ],
                }
            ],
            "usage": {"input_tokens": 0, "output_tokens": 0},
        }
        result = _parse_codex_response(data, "model")
        assert result["choices"][0]["message"]["content"] == "Part 1. Part 2."


# ---------------------------------------------------------------------------
# Provider availability
# ---------------------------------------------------------------------------


class TestProviderAvailability:
    def test_antigravity_not_available_no_creds(self):
        with patch("core.agent.oauth_providers.load_antigravity_accounts", return_value=None):
            assert is_antigravity_available() is False

    def test_antigravity_available_with_creds(self):
        storage = AccountStorage(
            accounts=[{"email": "x@y.com", "refreshToken": "tok"}],
        )
        with patch("core.agent.oauth_providers.load_antigravity_accounts", return_value=storage):
            assert is_antigravity_available() is True

    def test_codex_not_available_no_creds(self):
        with patch("core.agent.oauth_providers.load_codex_accounts", return_value=None):
            assert is_codex_available() is False

    def test_codex_available_with_creds(self):
        storage = AccountStorage(
            accounts=[{"account_id": "acc1", "refresh_token": "tok"}],
        )
        with patch("core.agent.oauth_providers.load_codex_accounts", return_value=storage):
            assert is_codex_available() is True

    def test_get_available_providers_none(self):
        with patch("core.agent.oauth_providers.load_antigravity_accounts", return_value=None), \
             patch("core.agent.oauth_providers.load_codex_accounts", return_value=None):
            assert get_available_providers() == []

    def test_get_available_providers_both(self):
        ag_storage = AccountStorage(accounts=[{"email": "a@b.com", "refreshToken": "t"}])
        codex_storage = AccountStorage(accounts=[{"account_id": "x", "refresh_token": "t"}])
        with patch("core.agent.oauth_providers.load_antigravity_accounts", return_value=ag_storage), \
             patch("core.agent.oauth_providers.load_codex_accounts", return_value=codex_storage):
            providers = get_available_providers()
            assert "antigravity" in providers
            assert "codex" in providers


# ---------------------------------------------------------------------------
# Load auth from storage
# ---------------------------------------------------------------------------


class TestLoadAuth:
    def test_load_antigravity_auth_none(self):
        with patch("core.agent.oauth_providers.load_antigravity_accounts", return_value=None):
            assert load_antigravity_auth() is None

    def test_load_antigravity_auth_empty_accounts(self):
        storage = AccountStorage(accounts=[])
        with patch("core.agent.oauth_providers.load_antigravity_accounts", return_value=storage):
            assert load_antigravity_auth() is None

    def test_load_antigravity_auth_success(self):
        storage = AccountStorage(
            accounts=[{
                "email": "user@gmail.com",
                "refreshToken": "my-refresh-token",
                "projectId": "proj-1",
            }],
        )
        with patch("core.agent.oauth_providers.load_antigravity_accounts", return_value=storage):
            auth = load_antigravity_auth()
            assert auth is not None
            assert auth.refresh_token == "my-refresh-token"
            assert auth.email == "user@gmail.com"
            assert auth.project_id == "proj-1"

    def test_load_codex_auth_none(self):
        with patch("core.agent.oauth_providers.load_codex_accounts", return_value=None):
            assert load_codex_auth() is None

    def test_load_codex_auth_success(self):
        storage = AccountStorage(
            accounts=[{
                "account_id": "acc-42",
                "refresh_token": "codex-refresh",
                "email": "user@openai.com",
            }],
        )
        with patch("core.agent.oauth_providers.load_codex_accounts", return_value=storage):
            auth = load_codex_auth()
            assert auth is not None
            assert auth.refresh_token == "codex-refresh"
            assert auth.account_id == "acc-42"


# ---------------------------------------------------------------------------
# AntigravityQuotaExhausted
# ---------------------------------------------------------------------------


class TestAntigravityQuotaExhausted:
    def test_exception_attributes(self):
        exc = AntigravityQuotaExhausted("gemini-3-flash", 0.15, 0.20)
        assert exc.model == "gemini-3-flash"
        assert exc.remaining_fraction == 0.15
        assert exc.threshold == 0.20

    def test_exception_message_contains_percentages(self):
        exc = AntigravityQuotaExhausted("gemini-3-flash", 0.10, 0.20)
        msg = str(exc)
        assert "10%" in msg
        assert "20%" in msg
        assert "gemini-3-flash" in msg

    def test_is_exception_subclass(self):
        exc = AntigravityQuotaExhausted("m", 0.0, 0.2)
        assert isinstance(exc, Exception)


# ---------------------------------------------------------------------------
# AntigravityQuotaTracker
# ---------------------------------------------------------------------------


class TestAntigravityQuotaTracker:
    """Tests for quota protection tracker."""

    def _make_tracker(self, **kwargs):
        """Create a tracker with short defaults for testing."""
        defaults = {
            "threshold": 0.20,
            "max_requests_per_window": 10,
            "window_seconds": 60,
            "cooldown_seconds": 5,
        }
        defaults.update(kwargs)
        return AntigravityQuotaTracker(**defaults)

    # -- check_before_call ---------------------------------------------------

    def test_allows_call_when_no_data(self):
        tracker = self._make_tracker()
        # Should not raise
        tracker.check_before_call("gemini-3-flash")

    def test_allows_call_when_quota_healthy(self):
        tracker = self._make_tracker()
        tracker.update_quota("gemini-3-flash", 0.80)
        tracker.check_before_call("gemini-3-flash")

    def test_blocks_when_quota_below_threshold(self):
        tracker = self._make_tracker()
        tracker.update_quota("gemini-3-flash", 0.15)
        with pytest.raises(AntigravityQuotaExhausted) as exc_info:
            tracker.check_before_call("gemini-3-flash")
        assert exc_info.value.model == "gemini-3-flash"
        assert exc_info.value.remaining_fraction == 0.15

    def test_blocks_when_quota_at_threshold(self):
        tracker = self._make_tracker(threshold=0.20)
        tracker.update_quota("gemini-3-flash", 0.20)
        with pytest.raises(AntigravityQuotaExhausted):
            tracker.check_before_call("gemini-3-flash")

    def test_blocks_when_on_cooldown(self):
        tracker = self._make_tracker(cooldown_seconds=300)
        # Put on cooldown by setting low quota
        tracker.update_quota("gemini-3-flash", 0.05)
        with pytest.raises(AntigravityQuotaExhausted):
            tracker.check_before_call("gemini-3-flash")

    def test_blocks_when_max_requests_reached(self):
        tracker = self._make_tracker(max_requests_per_window=3)
        for _ in range(3):
            tracker.record_request("gemini-3-flash")
        with pytest.raises(AntigravityQuotaExhausted):
            tracker.check_before_call("gemini-3-flash")

    def test_allows_after_requests_expire(self):
        tracker = self._make_tracker(max_requests_per_window=2, window_seconds=1)
        tracker.record_request("gemini-3-flash")
        tracker.record_request("gemini-3-flash")
        # Manually expire old requests by backdating them
        tracker._request_log["gemini-3-flash"] = [
            time.monotonic() - 100,
            time.monotonic() - 100,
        ]
        tracker.check_before_call("gemini-3-flash")

    # -- record_request / update_quota --------------------------------------

    def test_record_request_adds_entry(self):
        tracker = self._make_tracker()
        tracker.record_request("gemini-3-flash")
        tracker.record_request("gemini-3-flash")
        status = tracker.get_status("gemini-3-flash")
        assert status["requests_in_window"] == 2

    def test_update_quota_stores_fraction(self):
        tracker = self._make_tracker()
        tracker.update_quota("gemini-3-flash", 0.55)
        status = tracker.get_status("gemini-3-flash")
        assert status["remaining_fraction"] == 0.55

    def test_update_quota_triggers_cooldown_when_low(self):
        tracker = self._make_tracker(threshold=0.20)
        tracker.update_quota("gemini-3-flash", 0.10)
        status = tracker.get_status("gemini-3-flash")
        assert status["on_cooldown"] is True

    def test_update_quota_no_cooldown_when_healthy(self):
        tracker = self._make_tracker(threshold=0.20)
        tracker.update_quota("gemini-3-flash", 0.50)
        status = tracker.get_status("gemini-3-flash")
        assert status["on_cooldown"] is False

    # -- get_status ----------------------------------------------------------

    def test_get_status_fresh_model(self):
        tracker = self._make_tracker()
        status = tracker.get_status("unknown-model")
        assert status["model"] == "unknown-model"
        assert status["requests_in_window"] == 0
        assert status["remaining_fraction"] is None
        assert status["on_cooldown"] is False
        assert status["cooldown_remaining_seconds"] == 0

    def test_get_status_after_quota_update(self):
        tracker = self._make_tracker()
        tracker.update_quota("claude-sonnet", 0.35)
        status = tracker.get_status("claude-sonnet")
        assert status["remaining_fraction"] == 0.35
        assert status["threshold"] == 0.20

    # -- clear_cooldown / reset -----------------------------------------------

    def test_clear_cooldown(self):
        tracker = self._make_tracker()
        tracker.update_quota("gemini-3-flash", 0.05)  # triggers cooldown
        assert tracker.get_status("gemini-3-flash")["on_cooldown"] is True
        tracker.clear_cooldown("gemini-3-flash")
        assert tracker.get_status("gemini-3-flash")["on_cooldown"] is False

    def test_reset_clears_all(self):
        tracker = self._make_tracker()
        tracker.record_request("gemini-3-flash")
        tracker.update_quota("gemini-3-flash", 0.05)
        tracker.reset()
        status = tracker.get_status("gemini-3-flash")
        assert status["requests_in_window"] == 0
        assert status["remaining_fraction"] is None
        assert status["on_cooldown"] is False

    # -- cached quota expiry --------------------------------------------------

    def test_cached_quota_expires(self):
        tracker = self._make_tracker(window_seconds=1)
        tracker.update_quota("gemini-3-flash", 0.15)
        # Manually expire cache by backdating
        tracker._quota_cache["gemini-3-flash"] = (
            0.15,
            time.monotonic() - 1000,
        )
        # Expired cache → treated as unknown → allowed
        tracker.clear_cooldown("gemini-3-flash")
        tracker.check_before_call("gemini-3-flash")  # should not raise

    # -- per-model isolation --------------------------------------------------

    def test_per_model_isolation(self):
        tracker = self._make_tracker()
        tracker.update_quota("gemini-3-flash", 0.05)
        # gemini-3-flash is blocked, but claude-sonnet should be fine
        with pytest.raises(AntigravityQuotaExhausted):
            tracker.check_before_call("gemini-3-flash")
        tracker.check_before_call("claude-sonnet")  # should not raise


# ---------------------------------------------------------------------------
# Get quota tracker singleton
# ---------------------------------------------------------------------------


class TestGetQuotaTracker:
    def test_returns_tracker_instance(self):
        # Reset module-level singleton for this test
        import core.agent.oauth_providers as mod
        old = mod._quota_tracker
        try:
            mod._quota_tracker = None
            t1 = get_quota_tracker()
            t2 = get_quota_tracker()
            assert isinstance(t1, AntigravityQuotaTracker)
            assert t1 is t2  # singleton
        finally:
            mod._quota_tracker = old
