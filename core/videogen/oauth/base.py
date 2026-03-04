"""OAuth session manager — base class for Layer 2 authentication.

Stores session data (cookies/tokens) with expiration tracking.
Persists to DB (videogen_accounts.session_data) and refreshes
via Playwright when expired.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any


@dataclass
class SessionEntry:
    """A stored session for one account."""
    account_id: str
    data: dict[str, Any]
    expires_at: datetime
    created_at: datetime = field(default_factory=datetime.utcnow)


class OAuthSessionManager:
    """In-memory session cache with expiration tracking.

    Usage::

        mgr = OAuthSessionManager()
        mgr.set_session("acc_1", {"cookie": "abc"}, expires_at=...)
        if mgr.is_expired("acc_1"):
            # refresh via Playwright / OAuth flow
            ...
        session = mgr.get_session("acc_1")
    """

    def __init__(self) -> None:
        self._sessions: dict[str, SessionEntry] = {}

    def set_session(
        self,
        account_id: str,
        data: dict[str, Any],
        *,
        expires_at: datetime | None = None,
        ttl_hours: float = 24,
    ) -> None:
        """Store a session for an account.

        If *expires_at* is not given, defaults to *ttl_hours* from now.
        """
        if expires_at is None:
            expires_at = datetime.utcnow() + timedelta(hours=ttl_hours)
        self._sessions[account_id] = SessionEntry(
            account_id=account_id,
            data=data,
            expires_at=expires_at,
        )

    def get_session(self, account_id: str) -> dict[str, Any] | None:
        """Return session data, or None if no session exists."""
        entry = self._sessions.get(account_id)
        if entry is None:
            return None
        return entry.data

    def is_expired(self, account_id: str) -> bool:
        """Return True if the session is expired or doesn't exist."""
        entry = self._sessions.get(account_id)
        if entry is None:
            return True
        return datetime.utcnow() >= entry.expires_at

    def remove_session(self, account_id: str) -> None:
        """Remove a stored session."""
        self._sessions.pop(account_id, None)

    def get_expiry(self, account_id: str) -> datetime | None:
        """Return the expiration time of a session, or None."""
        entry = self._sessions.get(account_id)
        if entry is None:
            return None
        return entry.expires_at

    def list_sessions(self) -> list[str]:
        """Return all account IDs with stored sessions."""
        return list(self._sessions.keys())

    def list_expired(self) -> list[str]:
        """Return account IDs whose sessions are expired."""
        now = datetime.utcnow()
        return [
            aid for aid, entry in self._sessions.items()
            if now >= entry.expires_at
        ]

    def clear_all(self) -> None:
        """Remove all stored sessions."""
        self._sessions.clear()
