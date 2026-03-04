"""Account Pool — manages the pool of video-gen accounts.

Loads accounts from database, instantiates the correct adapter for each,
provides health checks, and tracks account state (depleted, rate-limited).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from core.videogen.adapters.base import BaseAdapter
from core.videogen.adapters.fal_adapter import FalAdapter
from core.videogen.adapters.piapi_adapter import PiAPIAdapter
from core.videogen.adapters.wavespeed_adapter import WaveSpeedAdapter
from core.videogen.adapters.runway_adapter import RunwayAdapter
from core.videogen.adapters.sora_adapter import SoraAdapter
from core.videogen.adapters.veo_adapter import VeoAdapter
from core.videogen.adapters.hailuo_adapter import HailuoAdapter
from core.videogen.adapters.playwright_adapter import PlaywrightAdapter
from core.videogen.oauth.base import OAuthSessionManager

logger = logging.getLogger(__name__)

# Layer priority: lower = preferred
LAYER_PRIORITY = {"api": 1, "oauth": 2, "playwright": 3}

# Aggregator → adapter class mapping
AGGREGATOR_ADAPTERS = {
    "fal": FalAdapter,
    "piapi": PiAPIAdapter,
    "wavespeed": WaveSpeedAdapter,
}

# Direct provider → adapter class mapping
DIRECT_ADAPTERS = {
    "runway": RunwayAdapter,
    "sora": SoraAdapter,
    "veo": VeoAdapter,
    "hailuo": HailuoAdapter,
}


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

    def add_account(self, account: dict[str, Any]) -> None:
        """Add a single account to the pool."""
        acc_id = str(account.get("id", ""))
        if acc_id:
            self._accounts[acc_id] = account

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
                    cls = AGGREGATOR_ADAPTERS[aggregator]
                    if cls == PiAPIAdapter:
                        byoa = account.get("account_type") == "api_byoa"
                        return cls(
                            api_key=credentials, model=model, byoa=byoa
                        )
                    return cls(api_key=credentials, model=model)

                if provider in DIRECT_ADAPTERS:
                    cls = DIRECT_ADAPTERS[provider]
                    return cls(api_key=credentials)

                # Fallback: try fal.ai for any provider
                try:
                    return FalAdapter(api_key=credentials, model=model)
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
        now = datetime.utcnow()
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
            datetime.utcnow() + timedelta(seconds=retry_after_seconds)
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
            if datetime.utcnow() < self._rate_limited[account_id]:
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
