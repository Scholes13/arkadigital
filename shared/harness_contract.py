from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from shared.agent_lane_config import load_agent_lane_config


@dataclass(frozen=True)
class RoleConfig:
    name: str
    preferred_type: str
    fallback_types: list[str]
    lane: str
    description: str
    metadata: dict


@dataclass(frozen=True)
class HarnessContract:
    path: str
    version: int
    superpowers: dict[str, str]
    execution_types: list[str]
    roles: dict[str, RoleConfig]


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _default_contract_path() -> Path:
    return _repo_root() / "config" / "harness_contract.json"


@lru_cache(maxsize=4)
def load_harness_contract(contract_path: str | None = None) -> HarnessContract:
    path = Path(contract_path) if contract_path else _default_contract_path()
    raw = json.loads(path.read_text(encoding="utf-8"))

    roles: dict[str, RoleConfig] = {}
    for role_name, role_data in raw["roles"].items():
        roles[role_name] = RoleConfig(
            name=role_name,
            preferred_type=role_data["preferred_type"],
            fallback_types=role_data.get("fallback_types", []),
            lane=role_data["lane"],
            description=role_data.get("description", ""),
            metadata=role_data.get("metadata", {}),
        )

    return HarnessContract(
        path=str(path),
        version=int(raw["version"]),
        superpowers=raw["superpowers"],
        execution_types=raw["execution_types"],
        roles=roles,
    )


def validate_harness_contract(
    contract_path: str | None = None,
    lane_config_path: str | None = None,
) -> list[str]:
    """
    Validate harness contract against agent lane config.
    Mode-qualified lane references use the format "<lane>:<mode>", for example
    "qa:read_only" or "qa:test_asset_work".
    Returns list of validation problems (empty if valid).
    Raises ValueError if critical validation fails.
    """
    contract = load_harness_contract(contract_path)
    lane_config = load_agent_lane_config(lane_config_path)

    problems: list[str] = []

    for role_name, role in contract.roles.items():
        if role.lane not in lane_config.lanes:
            raise ValueError(
                f"Role '{role_name}' references unknown lane '{role.lane}'. "
                f"Available lanes: {', '.join(sorted(lane_config.lanes.keys()))}"
            )

        if "lane_modes" in role.metadata:
            lane_data = lane_config.lanes[role.lane]
            if "modes" not in lane_data:
                problems.append(
                    f"Role '{role_name}' specifies lane_modes but lane '{role.lane}' has no modes"
                )
            else:
                for mode_key, mode_ref in role.metadata["lane_modes"].items():
                    if ":" in mode_ref:
                        lane_part, mode_part = mode_ref.split(":", 1)
                        if lane_part != role.lane:
                            problems.append(
                                f"Role '{role_name}' mode_ref '{mode_ref}' lane mismatch (expected '{role.lane}')"
                            )
                        if mode_part not in lane_data["modes"]:
                            problems.append(
                                f"Role '{role_name}' references unknown mode '{mode_part}' in lane '{role.lane}'"
                            )

    known_types = {"worker", "explorer", "reviewer", "debugger", "planner", "default"}
    for exec_type in contract.execution_types:
        if exec_type not in known_types:
            problems.append(f"Unknown execution_type '{exec_type}'")

    for role_name, role in contract.roles.items():
        if role.preferred_type not in contract.execution_types:
            problems.append(
                f"Role '{role_name}' preferred_type '{role.preferred_type}' not in execution_types"
            )
        if role.preferred_type in role.fallback_types:
            problems.append(
                f"Role '{role_name}' fallback_types must not repeat preferred_type '{role.preferred_type}'"
            )
        if len(role.fallback_types) != len(set(role.fallback_types)):
            problems.append(f"Role '{role_name}' fallback_types must be unique")
        for fallback in role.fallback_types:
            if fallback not in contract.execution_types:
                problems.append(
                    f"Role '{role_name}' fallback_type '{fallback}' not in execution_types"
                )

    return problems


def build_harness_summary(contract_path: str | None = None) -> str:
    """Build human-readable summary of harness contract."""
    contract = load_harness_contract(contract_path)

    lines: list[str] = []
    lines.append("Harness Contract Summary")
    lines.append("=" * 60)
    lines.append(f"Version: {contract.version}")
    lines.append(
        f"Superpowers: process_authority={contract.superpowers.get('process_authority', 'unknown')}"
    )
    lines.append(f"Execution Types: {', '.join(contract.execution_types)}")
    lines.append("")
    lines.append("Role Mappings:")
    lines.append("-" * 60)

    for role_name in sorted(contract.roles.keys()):
        role = contract.roles[role_name]
        if "lane_modes" in role.metadata:
            for mode_key, mode_ref in role.metadata["lane_modes"].items():
                exec_type = "explorer" if mode_key == "read_only" else "worker"
                lines.append(f"{role_name}[{mode_key}] -> {exec_type} -> {mode_ref}")
        else:
            lines.append(f"{role_name} -> {role.preferred_type} -> {role.lane}")

    return "\n".join(lines)
