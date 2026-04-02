from pathlib import Path

import pytest

from shared.agent_lane_config import get_lane_profile, load_agent_lane_config


def test_load_default_agent_lane_config_has_expected_providers():
    config = load_agent_lane_config()

    assert Path(config.path).name == "agent_lanes.json"
    assert config.providers["router9"].type == "openai_compatible"
    assert config.providers["router9"].base_url == "http://localhost:20128/v1"
    assert config.providers["codex_builtin"].type == "codex_builtin"


def test_worker_lane_prefers_coder_with_codex_fallback():
    profile = get_lane_profile("worker")

    assert profile.primary.provider == "router9"
    assert profile.primary.model == "Coder"
    assert profile.fallback.provider == "codex_builtin"
    assert profile.fallback.model == "gpt-5.4"


def test_debugger_lane_prefers_debugger_combo():
    profile = get_lane_profile("debugger")

    assert profile.primary.provider == "router9"
    assert profile.primary.model == "Debugger"
    assert profile.fallback.provider == "codex_builtin"
    assert profile.fallback.model == "gpt-5.4"


def test_explorer_lane_prefers_viewer_combo():
    profile = get_lane_profile("explorer")

    assert profile.primary.provider == "router9"
    assert profile.primary.model == "Viewer"
    assert profile.fallback.provider == "codex_builtin"
    assert profile.fallback.model == "gpt-5.4"


def test_qa_modes_split_read_only_and_test_asset_work():
    read_only = get_lane_profile("qa", mode="read_only")
    test_asset = get_lane_profile("qa", mode="test_asset_work")

    assert read_only.primary.model == "Viewer"
    assert test_asset.primary.model == "Coder"
    assert read_only.fallback.model == "gpt-5.4"
    assert test_asset.fallback.model == "gpt-5.4"


def test_unknown_lane_raises_key_error():
    with pytest.raises(KeyError):
        get_lane_profile("unknown-lane")
