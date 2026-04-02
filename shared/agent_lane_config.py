from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    type: str
    base_url: str | None = None
    api_key_env: str | None = None
    supports_models_endpoint: bool = False


@dataclass(frozen=True)
class RouteTarget:
    provider: str
    model: str
    timeout_ms: int | None = None
    retries: int | None = None


@dataclass(frozen=True)
class LaneProfile:
    lane: str
    description: str
    primary: RouteTarget
    fallback: RouteTarget
    mode: str | None = None


@dataclass(frozen=True)
class AgentLaneConfig:
    path: str
    version: int
    default_timeout_ms: int
    default_retries: int
    providers: dict[str, ProviderConfig]
    lanes: dict


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _default_config_path() -> Path:
    return _repo_root() / "config" / "agent_lanes.json"


def _build_provider_configs(raw_providers: dict[str, dict]) -> dict[str, ProviderConfig]:
    providers: dict[str, ProviderConfig] = {}
    for name, raw in raw_providers.items():
        providers[name] = ProviderConfig(
            name=name,
            type=raw["type"],
            base_url=raw.get("base_url"),
            api_key_env=raw.get("api_key_env"),
            supports_models_endpoint=bool(raw.get("supports_models_endpoint", False)),
        )
    return providers


def _build_target(raw_target: dict, *, default_timeout_ms: int, default_retries: int) -> RouteTarget:
    return RouteTarget(
        provider=raw_target["provider"],
        model=raw_target["model"],
        timeout_ms=raw_target.get("timeout_ms", default_timeout_ms),
        retries=raw_target.get("retries", default_retries),
    )


@lru_cache(maxsize=4)
def load_agent_lane_config(path: str | None = None) -> AgentLaneConfig:
    config_path = Path(path) if path else _default_config_path()
    raw = json.loads(config_path.read_text(encoding="utf-8"))

    return AgentLaneConfig(
        path=str(config_path),
        version=int(raw["version"]),
        default_timeout_ms=int(raw["default_timeout_ms"]),
        default_retries=int(raw["default_retries"]),
        providers=_build_provider_configs(raw["providers"]),
        lanes=raw["lanes"],
    )


def get_lane_profile(lane: str, *, mode: str | None = None, path: str | None = None) -> LaneProfile:
    config = load_agent_lane_config(path)
    if lane not in config.lanes:
        raise KeyError(f"Unknown lane: {lane}")

    lane_config = config.lanes[lane]
    description = lane_config.get("description", "")
    fallback = _build_target(
        lane_config["fallback"],
        default_timeout_ms=config.default_timeout_ms,
        default_retries=config.default_retries,
    )

    if "modes" in lane_config:
        selected_mode = mode or "read_only"
        if selected_mode not in lane_config["modes"]:
            raise KeyError(f"Unknown mode '{selected_mode}' for lane '{lane}'")
        primary = _build_target(
            lane_config["modes"][selected_mode],
            default_timeout_ms=config.default_timeout_ms,
            default_retries=config.default_retries,
        )
        return LaneProfile(
            lane=lane,
            description=description,
            primary=primary,
            fallback=fallback,
            mode=selected_mode,
        )

    primary = _build_target(
        lane_config["primary"],
        default_timeout_ms=config.default_timeout_ms,
        default_retries=config.default_retries,
    )
    return LaneProfile(
        lane=lane,
        description=description,
        primary=primary,
        fallback=fallback,
        mode=mode,
    )
