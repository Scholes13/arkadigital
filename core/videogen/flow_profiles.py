"""Backward-compatible wrappers for generic browser profile helpers."""

from __future__ import annotations

from core.videogen.browser_profiles import (
    BrowserProfileRuntime as FlowProfileRuntime,
)
from core.videogen.browser_profiles import (
    build_browser_profile_runtime as build_flow_profile_runtime,
)
from core.videogen.browser_profiles import (
    sanitize_browser_profile_name as sanitize_flow_profile_name,
)
