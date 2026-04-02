from pathlib import Path

import pytest

from shared.harness_contract import (
    build_harness_summary,
    load_harness_contract,
    validate_harness_contract,
)


def test_load_default_harness_contract_has_expected_files_and_roles():
    contract = load_harness_contract()

    assert Path(contract.path).name == "harness_contract.json"
    assert contract.roles["coder_backend"].preferred_type == "worker"
    assert contract.roles["coder_frontend"].preferred_type == "worker"
    assert contract.roles["reviewer"].preferred_type == "reviewer"
    assert contract.roles["debugger"].preferred_type == "debugger"
    assert contract.roles["qa"].metadata["lane_modes"]["read_only"] == "qa:read_only"
    assert contract.superpowers["process_authority"] == "primary"


def test_validate_harness_contract_matches_agent_lane_config():
    problems = validate_harness_contract()

    assert problems == []


def test_build_harness_summary_reports_role_and_lane_expectations():
    summary = build_harness_summary()

    assert "process_authority=primary" in summary
    assert "coder_backend -> worker -> worker" in summary
    assert "reviewer -> reviewer -> reviewer" in summary
    assert "qa[read_only] -> explorer -> qa:read_only" in summary
    assert "qa[test_asset_work] -> worker -> qa:test_asset_work" in summary


def test_validate_harness_contract_rejects_unknown_lane(tmp_path):
    contract_path = tmp_path / "harness_contract.json"
    contract_path.write_text(
        """
        {
          "version": 1,
          "superpowers": {
            "process_authority": "primary"
          },
          "execution_types": ["worker"],
          "roles": {
            "coder_backend": {
              "preferred_type": "worker",
              "fallback_types": [],
              "lane": "missing-lane"
            }
          }
        }
        """.strip(),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="missing-lane"):
        validate_harness_contract(contract_path=str(contract_path))


def test_validate_harness_contract_flags_contradictory_fallback_types(tmp_path):
    contract_path = tmp_path / "harness_contract.json"
    contract_path.write_text(
        """
        {
          "version": 1,
          "superpowers": {
            "process_authority": "primary"
          },
          "execution_types": ["worker", "explorer"],
          "roles": {
            "coder_backend": {
              "preferred_type": "worker",
              "fallback_types": ["worker"],
              "lane": "worker"
            }
          }
        }
        """.strip(),
        encoding="utf-8",
    )

    problems = validate_harness_contract(contract_path=str(contract_path))

    assert any("fallback_types must not repeat preferred_type" in problem for problem in problems)


def test_validate_harness_contract_flags_lane_modes_on_lane_without_modes(tmp_path):
    contract_path = tmp_path / "harness_contract.json"
    contract_path.write_text(
        """
        {
          "version": 1,
          "superpowers": {
            "process_authority": "primary"
          },
          "execution_types": ["worker", "explorer"],
          "roles": {
            "reviewer": {
              "preferred_type": "explorer",
              "fallback_types": [],
              "lane": "worker",
              "metadata": {
                "lane_modes": {
                  "read_only": "worker:read_only"
                }
              }
            }
          }
        }
        """.strip(),
        encoding="utf-8",
    )

    problems = validate_harness_contract(contract_path=str(contract_path))

    assert any("has no modes" in problem for problem in problems)
