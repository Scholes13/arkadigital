"""OAuth providers for free LLM access.

Provides OAuth authentication for two providers:

1. **Antigravity** (Google OAuth) — Access Gemini 3, Claude via Google's
   Antigravity API using your Google account. Requires Google account with
   access to the Antigravity/Gemini Code Assist service.

2. **Codex** (ChatGPT OAuth) — Access GPT-5.x / Codex models via ChatGPT
   Plus/Pro subscription OAuth. Uses your existing ChatGPT subscription.

Both providers use PKCE OAuth flow with local token storage and automatic
refresh.  Based on the `llm-provider-auth` Python port by Haayhur.

⚠️ WARNING: Antigravity may violate Google ToS.  Use at your own risk.
   Codex is for personal development use with your ChatGPT Plus/Pro sub.

Quota Protection
~~~~~~~~~~~~~~~~
Antigravity models have per-model rate limits.  The :class:`AntigravityQuotaTracker`
watches usage and raises :class:`AntigravityQuotaExhausted` when remaining
quota drops below a configurable threshold (default 20 %).  The Brain's
fallback loop catches this and auto-switches to the next candidate model,
protecting your Google account from ToS violations caused by aggressive
over-usage.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants — Antigravity (Google)
# ---------------------------------------------------------------------------

ANTIGRAVITY_CLIENT_ID = os.environ.get("ANTIGRAVITY_CLIENT_ID", "").strip()
ANTIGRAVITY_CLIENT_SECRET = os.environ.get("ANTIGRAVITY_CLIENT_SECRET", "").strip()

ANTIGRAVITY_SCOPES = [
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
]

ANTIGRAVITY_REDIRECT_URI = os.environ.get(
    "ANTIGRAVITY_REDIRECT_URI",
    "http://localhost:51121/oauth-callback",
)

ANTIGRAVITY_ENDPOINT_PROD = "https://cloudcode-pa.googleapis.com"
ANTIGRAVITY_ENDPOINT_DAILY = "https://daily-cloudcode-pa.sandbox.googleapis.com"
ANTIGRAVITY_ENDPOINT_AUTOPUSH = "https://autopush-cloudcode-pa.sandbox.googleapis.com"

ANTIGRAVITY_ENDPOINTS = [
    ANTIGRAVITY_ENDPOINT_PROD,
    ANTIGRAVITY_ENDPOINT_DAILY,
    ANTIGRAVITY_ENDPOINT_AUTOPUSH,
]

ANTIGRAVITY_HEADERS = {
    "User-Agent": "antigravity/1.15.8",
    "X-Goog-Api-Client": "google-cloud-sdk vscode_cloudshelleditor/0.1",
    "Client-Metadata": '{"ideType":"ANTIGRAVITY","platform":"WINDOWS","pluginType":"GEMINI"}',
}

ANTIGRAVITY_MODEL_MAPPINGS: dict[str, str] = {
    "antigravity-gemini-3-flash": "gemini-3-flash",
    "antigravity-gemini-3-pro-low": "gemini-3-pro-low",
    "antigravity-gemini-3-pro-high": "gemini-3-pro-high",
    "antigravity-claude-sonnet-4-6": "claude-sonnet-4-6",
    "antigravity-claude-opus-4-6-thinking-low": "claude-opus-4-6-thinking",
    "antigravity-claude-opus-4-6-thinking-medium": "claude-opus-4-6-thinking",
    "antigravity-claude-opus-4-6-thinking-high": "claude-opus-4-6-thinking",
    "antigravity-claude-opus-4-6-thinking-max": "claude-opus-4-6-thinking",
    # Backward-compatible aliases
    "antigravity-claude-sonnet-4-5": "claude-sonnet-4-6",
    "antigravity-claude-opus-4-5-thinking-low": "claude-opus-4-6-thinking",
    "antigravity-claude-opus-4-5-thinking-medium": "claude-opus-4-6-thinking",
    "antigravity-claude-opus-4-5-thinking-high": "claude-opus-4-6-thinking",
}

# ---------------------------------------------------------------------------
# Antigravity Quota Protection  (ToS safety)
# ---------------------------------------------------------------------------

# Default: auto-switch when remaining quota ≤ 20 %
ANTIGRAVITY_QUOTA_THRESHOLD: float = float(
    os.environ.get("ANTIGRAVITY_QUOTA_THRESHOLD", "0.20")
)

# Maximum requests per model per window before we force-skip (hard cap).
# This is a local safety net even when the quota API is unreachable.
ANTIGRAVITY_MAX_REQUESTS_PER_WINDOW: int = int(
    os.environ.get("ANTIGRAVITY_MAX_REQUESTS_PER_WINDOW", "50")
)

# Sliding window size in seconds (default 15 min = 900 s).
ANTIGRAVITY_WINDOW_SECONDS: int = int(
    os.environ.get("ANTIGRAVITY_WINDOW_SECONDS", "900")
)

# Cooldown in seconds after a model hits the threshold.
# During cooldown, the model is skipped entirely.
ANTIGRAVITY_COOLDOWN_SECONDS: int = int(
    os.environ.get("ANTIGRAVITY_COOLDOWN_SECONDS", "300")
)


class AntigravityQuotaExhausted(Exception):
    """Raised when Antigravity quota drops below the safety threshold.

    The Brain's fallback loop catches this to auto-switch to the next
    candidate model, protecting the Google account from over-usage.
    """

    def __init__(self, model: str, remaining_fraction: float, threshold: float) -> None:
        self.model = model
        self.remaining_fraction = remaining_fraction
        self.threshold = threshold
        pct_remaining = remaining_fraction * 100
        pct_threshold = threshold * 100
        super().__init__(
            f"Antigravity quota protection: {model} has {pct_remaining:.0f}% remaining "
            f"(threshold {pct_threshold:.0f}%). Auto-switching to next model."
        )


class AntigravityQuotaTracker:
    """In-memory quota tracker for Antigravity models.

    Provides two layers of protection:

    1. **Local request counter** — Tracks calls per model in a sliding window.
       If a model exceeds ``max_requests_per_window`` it is blocked even when
       the remote quota API is unreachable.

    2. **Remote quota fraction** — Caches ``remainingFraction`` values fetched
       from the Antigravity quota endpoint.  When the fraction drops below
       ``threshold`` the model is blocked and placed on cooldown.

    Thread-safety is not needed because Brain calls are ``await``-ed
    sequentially (single asyncio event loop).
    """

    def __init__(
        self,
        threshold: float | None = None,
        max_requests_per_window: int | None = None,
        window_seconds: int | None = None,
        cooldown_seconds: int | None = None,
    ) -> None:
        self.threshold = threshold if threshold is not None else ANTIGRAVITY_QUOTA_THRESHOLD
        self.max_requests = (
            max_requests_per_window
            if max_requests_per_window is not None
            else ANTIGRAVITY_MAX_REQUESTS_PER_WINDOW
        )
        self.window_seconds = (
            window_seconds if window_seconds is not None else ANTIGRAVITY_WINDOW_SECONDS
        )
        self.cooldown_seconds = (
            cooldown_seconds if cooldown_seconds is not None else ANTIGRAVITY_COOLDOWN_SECONDS
        )

        # model_name → list of request timestamps (monotonic)
        self._request_log: dict[str, list[float]] = {}

        # model_name → (remaining_fraction, fetch_timestamp)
        self._quota_cache: dict[str, tuple[float, float]] = {}

        # model_name → cooldown_expires_at (monotonic)
        self._cooldowns: dict[str, float] = {}

    # -- public API ----------------------------------------------------------

    def check_before_call(self, model: str) -> None:
        """Check whether *model* may be called.

        Raises :class:`AntigravityQuotaExhausted` if the model is on
        cooldown or the cached quota is below threshold.
        """
        now = time.monotonic()

        # 1. Cooldown check
        cooldown_until = self._cooldowns.get(model)
        if cooldown_until is not None and now < cooldown_until:
            remaining = self._get_cached_remaining(model)
            raise AntigravityQuotaExhausted(model, remaining, self.threshold)

        # 2. Cached quota check
        remaining = self._get_cached_remaining(model)
        if remaining is not None and remaining <= self.threshold:
            self._start_cooldown(model, now)
            raise AntigravityQuotaExhausted(model, remaining, self.threshold)

        # 3. Local hard cap check
        self._prune_old_requests(model, now)
        count = len(self._request_log.get(model, []))
        if count >= self.max_requests:
            self._start_cooldown(model, now)
            raise AntigravityQuotaExhausted(model, remaining or 0.0, self.threshold)

    def record_request(self, model: str) -> None:
        """Record that a request was made to *model*."""
        now = time.monotonic()
        self._request_log.setdefault(model, []).append(now)

    def update_quota(self, model: str, remaining_fraction: float) -> None:
        """Update the cached quota fraction for *model*.

        Parameters
        ----------
        model : str
            Antigravity model name (without ``antigravity/`` prefix).
        remaining_fraction : float
            Value between 0.0 (fully used) and 1.0 (fully available).
        """
        self._quota_cache[model] = (remaining_fraction, time.monotonic())
        logger.info(
            "Antigravity quota updated: %s → %.1f%% remaining",
            model,
            remaining_fraction * 100,
        )

        # If quota just dropped below threshold → immediate cooldown
        if remaining_fraction <= self.threshold:
            self._start_cooldown(model, time.monotonic())
            logger.warning(
                "Antigravity quota LOW for %s: %.1f%% remaining (threshold %.0f%%). "
                "Model will be skipped for %ds to protect account.",
                model,
                remaining_fraction * 100,
                self.threshold * 100,
                self.cooldown_seconds,
            )

    def get_status(self, model: str) -> dict[str, Any]:
        """Return a status dict for debugging/monitoring."""
        now = time.monotonic()
        self._prune_old_requests(model, now)
        remaining = self._get_cached_remaining(model)
        cooldown_until = self._cooldowns.get(model)
        return {
            "model": model,
            "requests_in_window": len(self._request_log.get(model, [])),
            "max_requests_per_window": self.max_requests,
            "remaining_fraction": remaining,
            "threshold": self.threshold,
            "on_cooldown": cooldown_until is not None and now < cooldown_until,
            "cooldown_remaining_seconds": (
                max(0, int(cooldown_until - now))
                if cooldown_until is not None and now < cooldown_until
                else 0
            ),
        }

    def clear_cooldown(self, model: str) -> None:
        """Manually clear cooldown for a model (e.g. after quota reset)."""
        self._cooldowns.pop(model, None)
        logger.info("Antigravity cooldown cleared for %s", model)

    def reset(self) -> None:
        """Reset all tracking state."""
        self._request_log.clear()
        self._quota_cache.clear()
        self._cooldowns.clear()

    # -- internals -----------------------------------------------------------

    def _get_cached_remaining(self, model: str) -> float | None:
        """Return cached remaining fraction, or None if no data."""
        entry = self._quota_cache.get(model)
        if entry is None:
            return None
        remaining, fetched_at = entry
        # Cache expires after 2× window to avoid stale data blocking forever
        if time.monotonic() - fetched_at > self.window_seconds * 2:
            return None
        return remaining

    def _start_cooldown(self, model: str, now: float) -> None:
        """Put a model on cooldown."""
        self._cooldowns[model] = now + self.cooldown_seconds

    def _prune_old_requests(self, model: str, now: float) -> None:
        """Remove request timestamps older than the window."""
        cutoff = now - self.window_seconds
        if model in self._request_log:
            self._request_log[model] = [
                t for t in self._request_log[model] if t > cutoff
            ]


# Module-level singleton so Brain and all callers share state.
_quota_tracker: AntigravityQuotaTracker | None = None


def get_quota_tracker() -> AntigravityQuotaTracker:
    """Get (or create) the module-level quota tracker singleton."""
    global _quota_tracker
    if _quota_tracker is None:
        _quota_tracker = AntigravityQuotaTracker()
    return _quota_tracker

# ---------------------------------------------------------------------------
# Constants — Codex (OpenAI ChatGPT)
# ---------------------------------------------------------------------------

CODEX_CLIENT_ID = os.environ.get(
    "CODEX_CLIENT_ID",
    "app_EMoamEEZ73f0CkXaXp7hrann",
)
CODEX_AUTHORIZE_URL = "https://auth.openai.com/oauth/authorize"
CODEX_TOKEN_URL = "https://auth.openai.com/oauth/token"
CODEX_REDIRECT_URI = os.environ.get(
    "CODEX_REDIRECT_URI",
    "http://localhost:1455/auth/callback",
)
CODEX_SCOPE = "openid profile email offline_access"
CODEX_BASE_URL = "https://chatgpt.com/backend-api"
CODEX_DUMMY_API_KEY = "chatgpt-oauth"
CODEX_HEADERS = {
    "OpenAI-Beta": "responses=experimental",
    "originator": "codex_cli_rs",
}
CODEX_DEFAULT_INSTRUCTIONS = "You are Codex, a helpful coding assistant."

CODEX_MODEL_MAPPINGS: dict[str, str] = {
    "gpt-5.3-codex": "gpt-5.3-codex",
    "gpt-5.2-codex": "gpt-5.2-codex",
    "gpt-5.2": "gpt-5.2",
    "gpt-5.1-codex": "gpt-5.1-codex",
    "gpt-5.1-codex-max": "gpt-5.1-codex-max",
    "gpt-5.1-codex-mini": "gpt-5.1-codex-mini",
    "gpt-5-codex": "gpt-5-codex",
    "codex-mini-latest": "codex-mini-latest",
}

# ---------------------------------------------------------------------------
# PKCE Helpers
# ---------------------------------------------------------------------------


def generate_pkce() -> tuple[str, str]:
    """Generate PKCE verifier + challenge pair."""
    verifier = secrets.token_urlsafe(32)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------


@dataclass
class AntigravityAuth:
    """Holds Antigravity (Google) OAuth credentials."""

    access_token: str
    refresh_token: str
    expires_at: float
    email: str | None = None
    project_id: str | None = None

    def is_expired(self, buffer_seconds: int = 60) -> bool:
        return time.time() >= (self.expires_at - buffer_seconds)

    def to_dict(self) -> dict[str, Any]:
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at,
            "email": self.email,
            "project_id": self.project_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AntigravityAuth:
        return cls(
            access_token=data.get("access_token", ""),
            refresh_token=data.get("refresh_token", ""),
            expires_at=data.get("expires_at", 0),
            email=data.get("email"),
            project_id=data.get("project_id"),
        )


@dataclass
class CodexAuth:
    """Holds OpenAI Codex OAuth credentials."""

    access_token: str
    refresh_token: str
    expires_at: float
    account_id: str | None = None
    email: str | None = None

    def is_expired(self, buffer_seconds: int = 60) -> bool:
        return time.time() >= (self.expires_at - buffer_seconds)

    def to_dict(self) -> dict[str, Any]:
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at,
            "account_id": self.account_id,
            "email": self.email,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CodexAuth:
        return cls(
            access_token=data.get("access_token", ""),
            refresh_token=data.get("refresh_token", ""),
            expires_at=data.get("expires_at", 0),
            account_id=data.get("account_id"),
            email=data.get("email"),
        )


@dataclass
class AccountStorage:
    """Generic account storage."""

    version: int = 1
    accounts: list[dict[str, Any]] = field(default_factory=list)
    active_index: int = 0

    def get_active_account(self) -> dict[str, Any] | None:
        if 0 <= self.active_index < len(self.accounts):
            return self.accounts[self.active_index]
        return self.accounts[0] if self.accounts else None


# ---------------------------------------------------------------------------
# Config directory
# ---------------------------------------------------------------------------


def _get_config_dir(subdir: str = "") -> Path:
    """Get config directory for credential storage."""
    if os.name == "nt":
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            base = Path(appdata) / "arka-llm-auth"
        else:
            base = Path.home() / ".config" / "arka-llm-auth"
    else:
        base = Path.home() / ".config" / "arka-llm-auth"
    if subdir:
        return base / subdir
    return base


# ---------------------------------------------------------------------------
# Antigravity — token management
# ---------------------------------------------------------------------------


def load_antigravity_accounts() -> AccountStorage | None:
    """Load saved Antigravity accounts from disk."""
    path = _get_config_dir() / "antigravity-accounts.json"

    # Also try legacy OpenCode location
    if not path.exists():
        legacy_paths = []
        if os.name == "nt":
            appdata = os.environ.get("APPDATA", "")
            if appdata:
                legacy_paths.append(Path(appdata) / "opencode" / "antigravity-accounts.json")
                legacy_paths.append(Path(appdata) / "langchain-antigravity" / "accounts.json")
        else:
            legacy_paths.append(Path.home() / ".config" / "opencode" / "antigravity-accounts.json")
            legacy_paths.append(Path.home() / ".config" / "langchain-antigravity" / "accounts.json")

        for lp in legacy_paths:
            if lp.exists():
                path = lp
                break
        else:
            return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return AccountStorage(
            version=data.get("version", 1),
            accounts=data.get("accounts", []),
            active_index=data.get("activeIndex", data.get("active_index", 0)),
        )
    except (json.JSONDecodeError, OSError):
        return None


def save_antigravity_accounts(storage: AccountStorage) -> None:
    """Save Antigravity accounts to disk."""
    path = _get_config_dir() / "antigravity-accounts.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "version": storage.version,
        "accounts": storage.accounts,
        "activeIndex": storage.active_index,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def load_antigravity_auth() -> AntigravityAuth | None:
    """Load the active Antigravity auth from stored accounts."""
    storage = load_antigravity_accounts()
    if not storage or not storage.accounts:
        return None
    account = storage.get_active_account()
    if not account:
        return None
    return AntigravityAuth(
        access_token="",  # Will be refreshed
        refresh_token=account.get("refreshToken", account.get("refresh_token", "")),
        expires_at=0,
        email=account.get("email"),
        project_id=account.get("projectId", account.get("project_id")),
    )


async def refresh_antigravity_token(auth: AntigravityAuth) -> AntigravityAuth:
    """Refresh an Antigravity access token using the refresh token."""
    if not auth.refresh_token:
        raise ValueError("Missing Antigravity refresh token")
    if not ANTIGRAVITY_CLIENT_ID or not ANTIGRAVITY_CLIENT_SECRET:
        raise ValueError(
            "ANTIGRAVITY_CLIENT_ID and ANTIGRAVITY_CLIENT_SECRET env vars required"
        )

    start_time = time.time()
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": auth.refresh_token,
                "client_id": ANTIGRAVITY_CLIENT_ID,
                "client_secret": ANTIGRAVITY_CLIENT_SECRET,
            },
        )

        if not response.is_success:
            raise ValueError(f"Antigravity token refresh failed: {response.text}")

        token_data = response.json()
        return AntigravityAuth(
            access_token=token_data.get("access_token", ""),
            refresh_token=token_data.get("refresh_token", auth.refresh_token),
            expires_at=start_time + token_data.get("expires_in", 3600),
            email=auth.email,
            project_id=auth.project_id,
        )


async def get_antigravity_token() -> str | None:
    """Get a valid Antigravity access token, refreshing if needed.

    Returns None if no credentials stored or refresh fails.
    """
    auth = load_antigravity_auth()
    if not auth:
        return None
    if not auth.refresh_token:
        return None

    try:
        refreshed = await refresh_antigravity_token(auth)
        return refreshed.access_token
    except Exception as exc:
        logger.warning("Antigravity token refresh failed: %s", exc)
        return None


async def get_antigravity_token_for_account(
    account_data: dict[str, Any],
) -> tuple[str, str | None]:
    """Get a valid token for a *specific* account dict from the pool.

    Returns (access_token, project_id).  Raises on failure.
    """
    refresh_token = account_data.get("refreshToken", account_data.get("refresh_token", ""))
    if not refresh_token:
        raise ValueError("Account has no refresh token")

    auth = AntigravityAuth(
        access_token="",
        refresh_token=refresh_token,
        expires_at=0,
        email=account_data.get("email"),
        project_id=account_data.get("projectId", account_data.get("project_id")),
    )
    refreshed = await refresh_antigravity_token(auth)
    return refreshed.access_token, refreshed.project_id


# ---------------------------------------------------------------------------
# Codex — token management
# ---------------------------------------------------------------------------


def load_codex_accounts() -> AccountStorage | None:
    """Load saved Codex accounts from disk."""
    path = _get_config_dir("codex") / "accounts.json"

    # Try legacy locations
    if not path.exists():
        legacy_paths = []
        if os.name == "nt":
            appdata = os.environ.get("APPDATA", "")
            if appdata:
                legacy_paths.append(Path(appdata) / "langchain-antigravity" / "codex" / "accounts.json")
        else:
            legacy_paths.append(Path.home() / ".config" / "langchain-antigravity" / "codex" / "accounts.json")

        for lp in legacy_paths:
            if lp.exists():
                path = lp
                break
        else:
            return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return AccountStorage(
            version=data.get("version", 1),
            accounts=data.get("accounts", []),
            active_index=data.get("activeIndex", data.get("active_index", 0)),
        )
    except (json.JSONDecodeError, OSError):
        return None


def save_codex_accounts(storage: AccountStorage) -> None:
    """Save Codex accounts to disk."""
    path = _get_config_dir("codex") / "accounts.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "version": storage.version,
        "accounts": storage.accounts,
        "activeIndex": storage.active_index,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _decode_jwt_payload(token: str) -> dict[str, Any] | None:
    """Decode a JWT token payload (no verification)."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        payload = parts[1]
        decoded = base64.urlsafe_b64decode(payload + "=" * (4 - len(payload) % 4))
        return json.loads(decoded)
    except Exception:
        return None


def load_codex_auth() -> CodexAuth | None:
    """Load the active Codex auth from stored accounts."""
    storage = load_codex_accounts()
    if not storage or not storage.accounts:
        return None
    account = storage.get_active_account()
    if not account:
        return None
    return CodexAuth(
        access_token="",
        refresh_token=account.get("refresh_token", account.get("refreshToken", "")),
        expires_at=0,
        account_id=account.get("account_id"),
        email=account.get("email"),
    )


async def refresh_codex_token(auth: CodexAuth) -> CodexAuth:
    """Refresh a Codex access token using the refresh token."""
    if not auth.refresh_token:
        raise ValueError("Missing Codex refresh token")

    start_time = time.time()
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            CODEX_TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": auth.refresh_token,
                "client_id": CODEX_CLIENT_ID,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

        if not response.is_success:
            raise ValueError(f"Codex token refresh failed: {response.text}")

        token_data = response.json()
        access_token = token_data.get("access_token", "")

        # Extract account info from JWT
        account_id = auth.account_id
        email = auth.email
        if access_token:
            payload = _decode_jwt_payload(access_token)
            if payload:
                auth_data = payload.get("https://api.openai.com/auth", {})
                if isinstance(auth_data, dict) and not account_id:
                    account_id = auth_data.get("chatgpt_account_id")
                if not email:
                    email = payload.get("email")

        return CodexAuth(
            access_token=access_token,
            refresh_token=token_data.get("refresh_token", auth.refresh_token),
            expires_at=start_time + token_data.get("expires_in", 3600),
            account_id=account_id,
            email=email,
        )


async def get_codex_token() -> str | None:
    """Get a valid Codex access token, refreshing if needed.

    Returns None if no credentials stored or refresh fails.
    """
    auth = load_codex_auth()
    if not auth:
        return None
    if not auth.refresh_token:
        return None

    try:
        refreshed = await refresh_codex_token(auth)
        return refreshed.access_token
    except Exception as exc:
        logger.warning("Codex token refresh failed: %s", exc)
        return None


async def get_codex_token_for_account(
    account_data: dict[str, Any],
) -> str:
    """Get a valid token for a *specific* Codex account dict from the pool.

    Returns access_token.  Raises on failure.
    """
    refresh_token = account_data.get("refresh_token", account_data.get("refreshToken", ""))
    if not refresh_token:
        raise ValueError("Account has no refresh token")

    auth = CodexAuth(
        access_token="",
        refresh_token=refresh_token,
        expires_at=0,
        account_id=account_data.get("account_id"),
        email=account_data.get("email"),
    )
    refreshed = await refresh_codex_token(auth)
    return refreshed.access_token


# ---------------------------------------------------------------------------
# Antigravity API call (direct, not via LiteLLM)
# ---------------------------------------------------------------------------


def _init_antigravity_pool() -> None:
    """Lazily load all Antigravity accounts into the account pool."""
    from core.agent.account_pool import get_account_pool

    pool = get_account_pool(
        "antigravity",
        max_requests_per_window=ANTIGRAVITY_MAX_REQUESTS_PER_WINDOW,
        window_seconds=ANTIGRAVITY_WINDOW_SECONDS,
        cooldown_seconds=ANTIGRAVITY_COOLDOWN_SECONDS,
        quota_threshold=ANTIGRAVITY_QUOTA_THRESHOLD,
    )
    if pool.size > 0:
        return  # already loaded

    storage = load_antigravity_accounts()
    if storage and storage.accounts:
        pool.load_accounts(storage.accounts)
        logger.info(
            "Antigravity account pool: loaded %d account(s)",
            pool.size,
        )


async def antigravity_completion(
    model: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.7,
    max_tokens: int = 2048,
    tools: list[dict[str, Any]] | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    """Call the Antigravity API directly with OAuth token.

    This bypasses LiteLLM and calls Google's Antigravity endpoint directly,
    which gives access to Gemini 3, Claude via Google OAuth for free.

    **Multi-account support**: If multiple accounts are stored, the pool
    rotates across them, skipping exhausted/cooldown ones automatically.

    **Quota protection**: Per-account tracking watches usage and raises
    :class:`AntigravityQuotaExhausted` (or ``AllAccountsExhausted``) when
    all accounts are exhausted, so the Brain auto-switches to the next
    provider tier.

    Parameters
    ----------
    model : str
        Antigravity model name (e.g. 'antigravity-gemini-3-flash')
    messages : list[dict]
    temperature : float
    max_tokens : int
    tools : list[dict], optional
    project_id : str, optional

    Returns
    -------
    dict
        Response in OpenAI-compatible format for _parse_response.

    Raises
    ------
    AntigravityQuotaExhausted
        When remaining quota is below threshold — caught by Brain fallback.
    """
    from core.agent.account_pool import AllAccountsExhausted, get_account_pool

    # Lazy-init: load all accounts into the pool on first call
    _init_antigravity_pool()
    pool = get_account_pool("antigravity")

    # ── Multi-account path ───────────────────────────────────────────────
    if pool.size > 0:
        return await _antigravity_call_with_pool(
            pool, model, messages,
            temperature=temperature,
            max_tokens=max_tokens,
            tools=tools,
            project_id=project_id,
        )

    # ── Single-account fallback (legacy: no pool) ────────────────────────
    tracker = get_quota_tracker()
    tracker.check_before_call(model)

    token = await get_antigravity_token()
    if not token:
        raise ValueError(
            "No Antigravity credentials found. "
            "Run 'ag-auth login' or install llm-provider-auth first."
        )

    return await _antigravity_api_call(
        token, model, messages,
        temperature=temperature,
        max_tokens=max_tokens,
        tools=tools,
        project_id=project_id,
        on_success=lambda m: tracker.record_request(m),
        on_rate_limit=lambda m: tracker.update_quota(m, 0.0),
    )


async def _antigravity_call_with_pool(
    pool: Any,
    model: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.7,
    max_tokens: int = 2048,
    tools: list[dict[str, Any]] | None = None,
    project_id: str | None = None,
) -> dict[str, Any]:
    """Try each account in the pool until one succeeds."""
    from core.agent.account_pool import AllAccountsExhausted

    # Try up to pool.size accounts
    for _ in range(pool.size):
        picked = pool.pick_account(model)
        if picked is None:
            break

        acct_data, acct_id = picked

        try:
            token, acct_project = await get_antigravity_token_for_account(acct_data)
            pid = project_id or acct_project or os.environ.get("ANTIGRAVITY_PROJECT_ID", "")

            result = await _antigravity_api_call(
                token, model, messages,
                temperature=temperature,
                max_tokens=max_tokens,
                tools=tools,
                project_id=pid,
                on_success=lambda m, aid=acct_id: pool.record_success(aid),
                on_rate_limit=lambda m, aid=acct_id: pool.record_rate_limit(aid),
            )
            return result

        except AntigravityQuotaExhausted:
            pool.record_rate_limit(acct_id)
            logger.info(
                "Antigravity account %s quota exhausted for model %s — rotating",
                acct_id,
                model,
            )
            continue
        except Exception as exc:
            pool.record_error(acct_id)
            logger.warning(
                "Antigravity account %s failed: %s — rotating",
                acct_id,
                exc,
            )
            continue

    # All accounts exhausted
    raise AllAccountsExhausted("antigravity", pool.size)


async def _antigravity_api_call(
    token: str,
    model: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.7,
    max_tokens: int = 2048,
    tools: list[dict[str, Any]] | None = None,
    project_id: str | None = None,
    on_success: Any = None,
    on_rate_limit: Any = None,
) -> dict[str, Any]:
    """Low-level Antigravity API call with a specific token."""
    backend_model = ANTIGRAVITY_MODEL_MAPPINGS.get(model, model)

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        **ANTIGRAVITY_HEADERS,
    }

    is_claude = "claude" in backend_model.lower()
    if is_claude:
        body = _build_antigravity_claude_request(
            backend_model, messages, temperature, max_tokens, tools
        )
    else:
        body = _build_antigravity_gemini_request(
            backend_model, messages, temperature, max_tokens, tools
        )

    pid = project_id or ""

    last_error: Exception | None = None
    async with httpx.AsyncClient(timeout=60.0) as client:
        for endpoint in ANTIGRAVITY_ENDPOINTS:
            try:
                url = (
                    f"{endpoint}/v1internal/projects/{pid}"
                    f"/locations/global/codeAssistChats:generateChat"
                    if pid
                    else f"{endpoint}/v1internal:generateChat"
                )
                resp = await client.post(url, headers=headers, json=body)

                if resp.is_success:
                    if on_success:
                        on_success(model)
                    parsed = _parse_antigravity_response(resp.json(), model)
                    return parsed

                if resp.status_code == 429:
                    if on_rate_limit:
                        on_rate_limit(model)
                    raise AntigravityQuotaExhausted(model, 0.0, ANTIGRAVITY_QUOTA_THRESHOLD)

                last_error = ValueError(
                    f"Antigravity API error: {resp.status_code} {resp.text}"
                )
            except AntigravityQuotaExhausted:
                raise
            except Exception as exc:
                last_error = exc
                continue

    raise last_error or ValueError("All Antigravity endpoints failed")


def _try_extract_quota_from_response(
    resp: httpx.Response,
    model: str,
    tracker: AntigravityQuotaTracker,
) -> None:
    """Try to extract quota information from response headers.

    Google APIs sometimes return quota hints in ``X-RateLimit-Remaining``
    or ``X-Goog-User-Project`` headers, or in the response body metadata.
    """
    try:
        # Check for standard rate-limit headers
        remaining_header = resp.headers.get("x-ratelimit-remaining")
        limit_header = resp.headers.get("x-ratelimit-limit")

        if remaining_header is not None and limit_header is not None:
            remaining = int(remaining_header)
            limit = int(limit_header)
            if limit > 0:
                fraction = remaining / limit
                tracker.update_quota(model, fraction)
                return

        # Check response body for usage metadata
        try:
            data = resp.json()
        except Exception:
            return

        usage_meta = data.get("usageMetadata", {})
        if not usage_meta:
            return

        # Some responses include quota hints in metadata
        remaining_fraction = usage_meta.get("remainingQuotaFraction")
        if remaining_fraction is not None:
            tracker.update_quota(model, float(remaining_fraction))
    except Exception:
        # Never let quota extraction errors break the call
        pass


def _build_antigravity_gemini_request(
    model: str,
    messages: list[dict[str, str]],
    temperature: float,
    max_tokens: int,
    tools: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    """Build request body for Gemini models via Antigravity."""
    contents = []
    system_instruction = None

    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        if role == "system":
            system_instruction = content
        elif role == "assistant":
            contents.append({
                "role": "model",
                "parts": [{"text": content}],
            })
        else:
            contents.append({
                "role": "user",
                "parts": [{"text": content}],
            })

    body: dict[str, Any] = {
        "model": f"models/{model}",
        "contents": contents,
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        },
    }
    if system_instruction:
        body["systemInstruction"] = {"parts": [{"text": system_instruction}]}

    return body


def _build_antigravity_claude_request(
    model: str,
    messages: list[dict[str, str]],
    temperature: float,
    max_tokens: int,
    tools: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    """Build request body for Claude models via Antigravity."""
    # Antigravity wraps Claude in a Gemini-compatible API
    return _build_antigravity_gemini_request(
        model, messages, temperature, max_tokens, tools
    )


def _parse_antigravity_response(data: dict[str, Any], model: str) -> dict[str, Any]:
    """Parse Antigravity response into OpenAI-compatible format."""
    # Antigravity returns in Gemini format
    candidates = data.get("candidates", [])
    content = ""
    if candidates:
        parts = candidates[0].get("content", {}).get("parts", [])
        if parts:
            content = parts[0].get("text", "")

    usage_meta = data.get("usageMetadata", {})

    # Return in a format compatible with Brain._parse_response
    return {
        "id": "antigravity-" + secrets.token_hex(8),
        "model": model,
        "choices": [
            {
                "message": {
                    "content": content,
                    "role": "assistant",
                    "tool_calls": None,
                },
                "index": 0,
            }
        ],
        "usage": {
            "prompt_tokens": usage_meta.get("promptTokenCount", 0),
            "completion_tokens": usage_meta.get("candidatesTokenCount", 0),
            "total_tokens": usage_meta.get("totalTokenCount", 0),
        },
    }


# ---------------------------------------------------------------------------
# Codex API call (direct, not via LiteLLM)
# ---------------------------------------------------------------------------


def _init_codex_pool() -> None:
    """Lazily load all Codex accounts into the account pool."""
    from core.agent.account_pool import get_account_pool

    pool = get_account_pool("codex")
    if pool.size > 0:
        return

    storage = load_codex_accounts()
    if storage and storage.accounts:
        pool.load_accounts(storage.accounts)
        logger.info("Codex account pool: loaded %d account(s)", pool.size)


async def codex_completion(
    model: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.7,
    max_tokens: int = 2048,
    tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Call the ChatGPT Codex backend directly with OAuth token.

    **Multi-account support**: If multiple accounts are stored, the pool
    rotates across them, skipping exhausted/error ones automatically.

    Parameters
    ----------
    model : str
        Codex model name (e.g. 'gpt-5.2-codex')
    messages : list[dict]
    temperature : float
    max_tokens : int
    tools : list[dict], optional

    Returns
    -------
    dict
        Response in OpenAI-compatible format for _parse_response.
    """
    from core.agent.account_pool import AllAccountsExhausted, get_account_pool

    _init_codex_pool()
    pool = get_account_pool("codex")

    # ── Multi-account path ───────────────────────────────────────────────
    if pool.size > 0:
        return await _codex_call_with_pool(
            pool, model, messages,
            temperature=temperature,
            max_tokens=max_tokens,
            tools=tools,
        )

    # ── Single-account fallback ──────────────────────────────────────────
    token = await get_codex_token()
    if not token:
        raise ValueError(
            "No Codex credentials found. "
            "Run 'codex-auth login' or install llm-provider-auth first."
        )
    return await _codex_api_call(
        token, model, messages,
        temperature=temperature,
        max_tokens=max_tokens,
        tools=tools,
    )


async def _codex_call_with_pool(
    pool: Any,
    model: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.7,
    max_tokens: int = 2048,
    tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Try each Codex account in the pool until one succeeds."""
    from core.agent.account_pool import AllAccountsExhausted

    for _ in range(pool.size):
        picked = pool.pick_account(model)
        if picked is None:
            break

        acct_data, acct_id = picked

        try:
            token = await get_codex_token_for_account(acct_data)
            result = await _codex_api_call(
                token, model, messages,
                temperature=temperature,
                max_tokens=max_tokens,
                tools=tools,
            )
            pool.record_success(acct_id)
            return result

        except Exception as exc:
            pool.record_error(acct_id)
            logger.warning(
                "Codex account %s failed: %s — rotating",
                acct_id,
                exc,
            )
            continue

    raise AllAccountsExhausted("codex", pool.size)


async def _codex_api_call(
    token: str,
    model: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.7,
    max_tokens: int = 2048,
    tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Low-level Codex API call with a specific token."""
    backend_model = CODEX_MODEL_MAPPINGS.get(model, model)

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        **CODEX_HEADERS,
    }

    input_items = []
    system_instructions = CODEX_DEFAULT_INSTRUCTIONS

    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        if role == "system":
            system_instructions = content
        else:
            input_items.append({"role": role, "content": content})

    body: dict[str, Any] = {
        "model": backend_model,
        "instructions": system_instructions,
        "input": input_items,
        "temperature": temperature,
        "max_output_tokens": max_tokens,
        "reasoning": {"effort": "medium", "summary": "auto"},
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(
            f"{CODEX_BASE_URL}/responses",
            headers=headers,
            json=body,
        )
        if resp.status_code == 429:
            raise ValueError(f"Codex rate limited: {resp.text}")
        if not resp.is_success:
            raise ValueError(f"Codex API error: {resp.status_code} {resp.text}")

        return _parse_codex_response(resp.json(), model)


def _parse_codex_response(data: dict[str, Any], model: str) -> dict[str, Any]:
    """Parse Codex Responses API output into OpenAI-compatible format."""
    # Extract text from output items
    content = ""
    output_items = data.get("output", [])
    for item in output_items:
        if item.get("type") == "message":
            for part in item.get("content", []):
                if part.get("type") == "output_text":
                    content += part.get("text", "")

    usage_data = data.get("usage", {})

    return {
        "id": data.get("id", "codex-" + secrets.token_hex(8)),
        "model": model,
        "choices": [
            {
                "message": {
                    "content": content,
                    "role": "assistant",
                    "tool_calls": None,
                },
                "index": 0,
            }
        ],
        "usage": {
            "prompt_tokens": usage_data.get("input_tokens", 0),
            "completion_tokens": usage_data.get("output_tokens", 0),
            "total_tokens": (
                usage_data.get("input_tokens", 0)
                + usage_data.get("output_tokens", 0)
            ),
        },
    }


# ---------------------------------------------------------------------------
# Provider availability check
# ---------------------------------------------------------------------------


def is_antigravity_available() -> bool:
    """Check if Antigravity credentials are stored."""
    return load_antigravity_auth() is not None


def is_codex_available() -> bool:
    """Check if Codex credentials are stored."""
    return load_codex_auth() is not None


def get_available_providers() -> list[str]:
    """List available OAuth providers."""
    providers = []
    if is_antigravity_available():
        providers.append("antigravity")
    if is_codex_available():
        providers.append("codex")
    return providers
