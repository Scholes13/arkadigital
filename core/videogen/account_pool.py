"""Account Pool — manages the pool of video-gen accounts.

Loads accounts from database, instantiates the correct adapter for each,
provides health checks, and tracks account state (depleted, rate-limited).
"""

from __future__ import annotations

import json
import logging
from importlib import import_module
from datetime import datetime, timedelta, timezone
from typing import Any

from core.videogen.adapters.base import BaseAdapter
from core.videogen.adapters.flow_adapter import FlowAdapter
from core.videogen.adapters.playwright_adapter import PlaywrightAdapter
from core.videogen.oauth.base import OAuthSessionManager
from shared.encryption import decrypt_credentials

logger = logging.getLogger(__name__)

# Layer priority: lower = preferred
LAYER_PRIORITY = {"api": 1, "oauth": 2, "playwright": 3}

# Aggregator → adapter class mapping
AGGREGATOR_ADAPTERS = {
    "fal": ("core.videogen.adapters.fal_adapter", "FalAdapter"),
    "piapi": ("core.videogen.adapters.piapi_adapter", "PiAPIAdapter"),
    "wavespeed": ("core.videogen.adapters.wavespeed_adapter", "WaveSpeedAdapter"),
}

# Direct provider → adapter class mapping
DIRECT_ADAPTERS = {
    "runway": ("core.videogen.adapters.runway_adapter", "RunwayAdapter"),
    "sora": ("core.videogen.adapters.sora_adapter", "SoraAdapter"),
    "veo": ("core.videogen.adapters.veo_adapter", "VeoAdapter"),
    "hailuo": ("core.videogen.adapters.hailuo_adapter", "HailuoAdapter"),
}


def _load_adapter_class(module_path: str, class_name: str):
    module = import_module(module_path)
    return getattr(module, class_name)


class AccountPool:
    """Registry of all video-gen accounts with adapter instantiation.

    Usage::

        pool = AccountPool()
        pool.load_accounts(account_dicts)
        adapter = pool.get_adapter(account_id)
        accounts = pool.get_active_accounts()
    """

    def __init__(self) -> None:
        self._accounts: dict[str, dict[str, Any]] = {}  # id → account dict
        self._adapters: dict[str, BaseAdapter] = {}      # id → adapter instance
        self._depleted: set[str] = set()
        self._rate_limited: dict[str, datetime] = {}     # id → retry_after
        self._session_mgr = OAuthSessionManager()

    # -- loading -------------------------------------------------------------

    def load_accounts(self, accounts: list[dict[str, Any]]) -> int:
        """Load account dicts into the pool. Returns count loaded."""
        count = 0
        for acc in accounts:
            acc_id = str(acc.get("id", ""))
            if not acc_id:
                continue
            self._accounts[acc_id] = acc
            count += 1
        return count

    def load_database_accounts(
        self,
        rows: list[dict[str, Any] | Any],
        *,
        encryption_key: str,
    ) -> int:
        """Load DB-shaped rows that store ciphertext in ``credentials_encrypted``."""
        count = 0
        for row in rows:
            try:
                normalized = self._normalize_database_account(
                    row,
                    encryption_key=encryption_key,
                )
            except ValueError as exc:
                acc_id = getattr(row, "id", None)
                if isinstance(row, dict):
                    acc_id = row.get("id", acc_id)
                logger.warning(
                    "Skipping unusable video-gen account %s: %s",
                    acc_id or "<unknown>",
                    exc,
                )
                continue
            if normalized is None:
                continue
            self.add_account(normalized)
            count += 1
        return count

    @staticmethod
    def _normalize_database_account(
        row: dict[str, Any] | Any,
        *,
        encryption_key: str,
    ) -> dict[str, Any] | None:
        raw = dict(row) if isinstance(row, dict) else {
            key: getattr(row, key)
            for key in (
                "id",
                "provider",
                "aggregator",
                "access_layer",
                "account_type",
                "account_name",
                "credentials_encrypted",
                "session_data",
                "session_expires_at",
                "credit_balance",
                "credit_unit",
                "daily_limit",
                "daily_used",
                "monthly_limit",
                "monthly_used",
                "subscription_plan",
                "models_available",
                "quality_tier",
                "priority",
                "status",
                "last_checked_at",
                "created_at",
            )
            if hasattr(row, key)
        }

        acc_id = str(raw.get("id", ""))
        if not acc_id:
            return None

        ciphertext = raw.pop("credentials_encrypted", None)
        credentials = raw.pop("credentials", None)

        if credentials is None and ciphertext:
            if not encryption_key:
                if not AccountPool._has_reusable_session(raw):
                    raise ValueError("CREDENTIAL_ENCRYPTION_KEY is required to load video-gen accounts")
            else:
                credentials = decrypt_credentials(ciphertext, encryption_key)

        if credentials is None:
            credentials = ""

        raw["id"] = acc_id
        raw["credentials"] = AccountPool._coerce_credentials(credentials)
        raw["session_expires_at"] = AccountPool._normalize_session_expiry(
            raw.get("session_expires_at")
        )
        return raw

    @staticmethod
    def _has_reusable_session(raw: dict[str, Any]) -> bool:
        session_data = raw.get("session_data")
        if not isinstance(session_data, dict) or not session_data:
            return False

        expires_at = AccountPool._normalize_session_expiry(raw.get("session_expires_at"))
        if expires_at is None:
            return True
        return expires_at > datetime.now(timezone.utc).replace(tzinfo=None)

    @staticmethod
    def _normalize_session_expiry(expires_at: Any) -> datetime | None:
        if not isinstance(expires_at, datetime):
            return None
        if expires_at.tzinfo is None:
            return expires_at
        return expires_at.astimezone(timezone.utc).replace(tzinfo=None)

    @staticmethod
    def _coerce_credentials(credentials: Any) -> str:
        if isinstance(credentials, str):
            return credentials
        if isinstance(credentials, dict):
            return json.dumps(credentials)
        return str(credentials)

    def add_account(self, account: dict[str, Any]) -> None:
        """Add a single account to the pool."""
        acc_id = str(account.get("id", ""))
        if acc_id:
            self._accounts[acc_id] = account
            self._hydrate_session(account)

    def _hydrate_session(self, account: dict[str, Any]) -> None:
        session_data = account.get("session_data")
        if not isinstance(session_data, dict) or not session_data:
            return

        acc_id = str(account.get("id", ""))
        if not acc_id:
            return

        expires_at = self._normalize_session_expiry(account.get("session_expires_at"))
        if expires_at is not None:
            self._session_mgr.set_session(
                acc_id,
                session_data,
                expires_at=expires_at,
            )
            return

        self._session_mgr.set_session(acc_id, session_data, ttl_hours=12)

    # -- adapter instantiation -----------------------------------------------

    def get_adapter(self, account_id: str) -> BaseAdapter | None:
        """Get or create an adapter for the given account.

        Returns None if the account doesn't exist or can't be adapted.
        """
        if account_id in self._adapters:
            return self._adapters[account_id]

        acc = self._accounts.get(account_id)
        if acc is None:
            return None

        adapter = self._create_adapter(acc)
        if adapter is not None:
            self._adapters[account_id] = adapter
        return adapter

    def _create_adapter(self, account: dict[str, Any]) -> BaseAdapter | None:
        """Instantiate the correct adapter class for an account."""
        layer = account.get("access_layer", "api")
        provider = account.get("provider", "")
        aggregator = account.get("aggregator")
        credentials = account.get("credentials", "")
        model = (account.get("models_available") or ["wan_2.6"])[0]
        acc_id = str(account.get("id", ""))

        try:
            if provider == "flow":
                parsed_credentials = FlowAdapter.parse_credentials(credentials)
                if not FlowAdapter.has_runtime_credentials(parsed_credentials):
                    logger.warning(
                        "Skipping Flow account %s because it is missing account-scoped runtime credentials",
                        acc_id,
                    )
                    return None
                return FlowAdapter(
                    account_id=acc_id,
                    credentials=parsed_credentials,
                )

            if layer == "playwright":
                # Parse credentials as email:password
                creds = self._parse_credentials(credentials)
                return PlaywrightAdapter(
                    provider=provider,
                    session_manager=self._session_mgr,
                    account_id=acc_id,
                    credentials=creds,
                )

            if layer in ("api", "oauth"):
                # API / OAuth use aggregator or direct adapter
                if aggregator and aggregator in AGGREGATOR_ADAPTERS:
                    module_path, class_name = AGGREGATOR_ADAPTERS[aggregator]
                    cls = _load_adapter_class(module_path, class_name)
                    if class_name == "PiAPIAdapter":
                        byoa = account.get("account_type") == "api_byoa"
                        return cls(
                            api_key=credentials, model=model, byoa=byoa
                        )
                    return cls(api_key=credentials, model=model)

                if provider in DIRECT_ADAPTERS:
                    module_path, class_name = DIRECT_ADAPTERS[provider]
                    cls = _load_adapter_class(module_path, class_name)
                    return cls(api_key=credentials)

                # Fallback: try fal.ai for any provider
                try:
                    cls = _load_adapter_class(
                        "core.videogen.adapters.fal_adapter",
                        "FalAdapter",
                    )
                    return cls(api_key=credentials, model=model)
                except ValueError:
                    logger.warning("No adapter for %s/%s", provider, aggregator)
                    return None

        except Exception as e:
            logger.error("Failed to create adapter for account %s: %s", acc_id, e)
            return None
        return None

    @staticmethod
    def _parse_credentials(credentials: str) -> dict[str, str]:
        """Parse 'email:password' into a dict."""
        if ":" in credentials:
            email, password = credentials.split(":", 1)
            return {"email": email, "password": password}
        return {"email": credentials, "password": ""}

    # -- account queries -----------------------------------------------------

    def get_account(self, account_id: str) -> dict[str, Any] | None:
        return self._accounts.get(account_id)

    def get_all_accounts(self) -> list[dict[str, Any]]:
        return list(self._accounts.values())

    def get_active_accounts(self) -> list[dict[str, Any]]:
        """Return accounts that are active and not depleted/rate-limited."""
        now = datetime.now(timezone.utc)
        results = []
        for acc_id, acc in self._accounts.items():
            if acc.get("status") not in ("active",):
                continue
            if acc_id in self._depleted:
                continue
            if acc_id in self._rate_limited:
                if now < self._rate_limited[acc_id]:
                    continue
                else:
                    del self._rate_limited[acc_id]
            results.append(acc)
        return results

    def get_accounts_for_model(self, model_name: str) -> list[dict[str, Any]]:
        """Return active accounts that have the given model available."""
        return [
            acc for acc in self.get_active_accounts()
            if model_name in (acc.get("models_available") or [])
        ]

    # -- state management ----------------------------------------------------

    def mark_depleted(self, account_id: str) -> None:
        """Mark an account as depleted (0 credits)."""
        self._depleted.add(account_id)
        if account_id in self._accounts:
            self._accounts[account_id]["status"] = "depleted"

    def mark_rate_limited(
        self, account_id: str, retry_after_seconds: int = 60
    ) -> None:
        """Mark an account as rate-limited until retry_after."""
        self._rate_limited[account_id] = (
            datetime.now(timezone.utc) + timedelta(seconds=retry_after_seconds)
        )

    def mark_active(self, account_id: str) -> None:
        """Re-activate a previously depleted/rate-limited account."""
        self._depleted.discard(account_id)
        self._rate_limited.pop(account_id, None)
        if account_id in self._accounts:
            self._accounts[account_id]["status"] = "active"

    def is_available(self, account_id: str) -> bool:
        """Check if an account is available for use."""
        if account_id in self._depleted:
            return False
        if account_id in self._rate_limited:
            if datetime.now(timezone.utc) < self._rate_limited[account_id]:
                return False
        acc = self._accounts.get(account_id)
        return acc is not None and acc.get("status") in ("active",)

    # -- sorting -------------------------------------------------------------

    def sort_by_priority(
        self, accounts: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Sort accounts: L1 → L2 → L3, then by priority, then credits."""
        def sort_key(acc):
            layer_prio = LAYER_PRIORITY.get(acc.get("access_layer", "api"), 9)
            prio = acc.get("priority", 10)
            balance = -(acc.get("credit_balance", 0))  # negate for desc sort
            return (layer_prio, prio, balance)

        return sorted(accounts, key=sort_key)
