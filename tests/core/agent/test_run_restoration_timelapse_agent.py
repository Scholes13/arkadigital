from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from scripts.run_restoration_timelapse_agent import build_parser, run_cli


class _FakeResult:
    def __init__(self) -> None:
        self.subniche_key = "restorasi:restorasi-mobil"
        self.artifacts_dir = "outputs/restoration/demo"
        self.publish_result = None
        self.creative_package = type(
            "CreativePackage",
            (),
            {
                "concept": "Restorasi Mobil Demo",
                "title": "Restorasi Mobil Demo",
            },
        )()
        self.production = type(
            "ProductionResult",
            (),
            {
                "timing_status": "good",
                "final_video_path": "outputs/restoration/demo/final.mp4",
            },
        )()


class _FakeAgent:
    def __init__(self, output_dir: str) -> None:
        self.output_dir = output_dir
        self.calls: list[dict[str, object]] = []

    async def run(self, *, subniche: str, concept: str | None, dry_run_publish: bool):
        self.calls.append(
            {
                "subniche": subniche,
                "concept": concept,
                "dry_run_publish": dry_run_publish,
            }
        )
        return _FakeResult()


def test_build_parser_parses_trial_arguments():
    parser = build_parser()

    args = parser.parse_args(
        [
            "--subniche",
            "restorasi:restorasi-mobil",
            "--concept",
            "mobil klasik",
            "--output-dir",
            "outputs/custom",
        ]
    )

    assert args.subniche == "restorasi:restorasi-mobil"
    assert args.concept == "mobil klasik"
    assert args.output_dir == "outputs/custom"
    assert args.publish is False


async def _run_cli_with_fake_agent(capsys):
    fake_agent = _FakeAgent(output_dir="outputs/demo")

    def factory(*, output_dir: str):
        fake_agent.output_dir = output_dir
        return fake_agent

    exit_code = await run_cli(
        [
            "--subniche",
            "restorasi:restorasi-mobil",
            "--concept",
            "mobil klasik",
            "--output-dir",
            "outputs/demo",
        ],
        agent_factory=factory,
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    return exit_code, payload, fake_agent


def test_run_cli_prints_summary_and_returns_zero(capsys):
    import asyncio

    exit_code, payload, fake_agent = asyncio.run(_run_cli_with_fake_agent(capsys))

    assert exit_code == 0
    assert payload["subniche"] == "restorasi:restorasi-mobil"
    assert payload["published"] is False
    assert fake_agent.calls == [
        {
            "subniche": "restorasi:restorasi-mobil",
            "concept": "mobil klasik",
            "dry_run_publish": True,
        }
    ]


def test_script_help_runs_when_executed_directly():
    repo_root = Path(__file__).resolve().parents[3]
    script_path = repo_root / "scripts" / "run_restoration_timelapse_agent.py"

    result = subprocess.run(
        [sys.executable, str(script_path), "--help"],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "Run the restoration timelapse agent locally." in result.stdout
