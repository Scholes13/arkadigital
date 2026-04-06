"""Helpers for isolated browser profile runtime metadata."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import PureWindowsPath


@dataclass(frozen=True)
class BrowserProfileRuntime:
    profile_name: str
    profile_slug: str
    browser_port: int
    cdp_url: str
    user_data_dir: str

    def credentials_payload(self) -> dict[str, str | int]:
        return {
            "cdp_url": self.cdp_url,
            "profile_name": self.profile_name,
            "profile_slug": self.profile_slug,
            "browser_port": self.browser_port,
            "user_data_dir": self.user_data_dir,
        }


def sanitize_browser_profile_name(profile_name: str) -> str:
    trimmed = str(profile_name or "").strip().lower()
    if not trimmed:
        return "main"
    slug = re.sub(r"[^a-z0-9]+", "-", trimmed)
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    return slug or "main"


def build_browser_profile_runtime(
    profile_name: str,
    *,
    port: int,
    local_app_data: str | None = None,
    user_data_dir: str | None = None,
) -> BrowserProfileRuntime:
    if port <= 0:
        raise ValueError("port must be positive")

    resolved_name = str(profile_name or "").strip() or "Browser Profile"
    profile_slug = sanitize_browser_profile_name(profile_name)
    app_data_root = (local_app_data or os.getenv("LOCALAPPDATA", "")).strip()
    if not app_data_root:
        raise ValueError("LOCALAPPDATA is required to build a browser profile runtime")

    resolved_user_data_dir = (user_data_dir or "").strip()
    if resolved_user_data_dir:
        normalized_user_data_dir = PureWindowsPath(resolved_user_data_dir).as_posix()
    else:
        normalized_user_data_dir = (
            PureWindowsPath(app_data_root) / "arka" / f"browser-cdp-{profile_slug}"
        ).as_posix()
    return BrowserProfileRuntime(
        profile_name=resolved_name,
        profile_slug=profile_slug,
        browser_port=port,
        cdp_url=f"http://127.0.0.1:{port}",
        user_data_dir=normalized_user_data_dir,
    )
