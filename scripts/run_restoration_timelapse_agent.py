"""Local trial entrypoint for the restoration timelapse agent."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Callable, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.agent.restoration_timelapse_agent import RestorationTimelapseAgent


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI parser for local restoration trials."""
    parser = argparse.ArgumentParser(description="Run the restoration timelapse agent locally.")
    parser.add_argument(
        "--subniche",
        required=True,
        help="Canonical or alias subniche key such as restorasi:restorasi-mobil",
    )
    parser.add_argument(
        "--concept",
        default=None,
        help="Optional concept override for the restoration idea.",
    )
    parser.add_argument(
        "--output-dir",
        default="outputs/restoration_timelapse",
        help="Directory for run artifacts.",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Publish after generation. Default is dry-run only.",
    )
    return parser


async def run_cli(
    argv: Sequence[str] | None = None,
    *,
    agent_factory: Callable[..., RestorationTimelapseAgent] = RestorationTimelapseAgent,
) -> int:
    """Execute the CLI and print a compact JSON summary."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    agent = agent_factory(output_dir=args.output_dir)
    result = await agent.run(
        subniche=args.subniche,
        concept=args.concept,
        dry_run_publish=not args.publish,
    )

    summary = {
        "subniche": result.subniche_key,
        "concept": result.creative_package.concept,
        "title": result.creative_package.title,
        "timing_status": result.production.timing_status,
        "final_video_path": result.production.final_video_path,
        "artifacts_dir": result.artifacts_dir,
        "published": result.publish_result is not None,
    }
    print(json.dumps(summary, indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Synchronous wrapper for CLI execution."""
    return asyncio.run(run_cli(argv))


if __name__ == "__main__":
    raise SystemExit(main())
