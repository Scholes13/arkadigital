"""Runtime bootstrap for Arka's backend agent system.

This module is the production composition root for the backend agent loop.
It wires together the existing Brain, MemoryManager, AgentOrchestrator,
HeartbeatChecker, and analyzer helpers into one cached in-process container.

The cached ``AgentSystem`` is process-local. FastAPI processes and Celery
worker processes each bootstrap their own runtime container.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.agent.brain import Brain, BrainResponse
from core.agent.heartbeat import HeartbeatChecker, HeartbeatResult
from core.agent.memory import MemoryManager
from core.agent.orchestrator import AgentOrchestrator
from core.analyzers.discovery import ContentDiscovery
from core.analyzers.learning import PlaybookBuilder
from core.analyzers.performance import PerformanceTracker
from core.analyzers.trend_analyzer import TrendAnalyzer
from shared.config import settings

logger = logging.getLogger(__name__)

_DEFAULT_AGENT_ID = "arka_main"
_DEFAULT_KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "config"
_BOOTSTRAP_LOCK = asyncio.Lock()


@dataclass
class AgentSystem:
    brain: Brain
    memory: MemoryManager
    orchestrator: AgentOrchestrator
    heartbeat: HeartbeatChecker
    trend_analyzer: TrendAnalyzer
    performance_tracker: PerformanceTracker
    playbook_builder: PlaybookBuilder
    content_discovery: ContentDiscovery
    llm_adapter: Any
    knowledge_dir: Path


_system: AgentSystem | None = None


def _llm_is_available() -> bool:
    return bool(settings.NINEROUTER_API_KEY)


async def _summarize_with_runtime_brain(brain: Brain, text: str) -> str:
    if not _llm_is_available():
        return text[:800]
    try:
        response = await brain.complete(text, "general", max_tokens=256)
        return response.content or text[:800]
    except Exception as exc:  # noqa: BLE001
        logger.warning("Falling back to extractive conversation summary: %s", exc)
        return text[:800]


async def _orchestrator_llm_adapter(
    brain: Brain,
    messages: list[dict[str, Any]],
    tools: Any | None,
) -> dict[str, Any]:
    task_type = "decision_making"
    response = await brain.complete_multi_turn(messages, task_type=task_type)
    return {
        "content": response.content,
        "tool_calls": response.tool_calls,
    }


def _build_heartbeat_runtime_snapshot(system: AgentSystem) -> dict[str, Any]:
    watchlist_channels = len(system.content_discovery.list_channels())
    tracked_posts = system.performance_tracker.stats()
    return {
        "memory": system.memory.stats(),
        "tracked_posts": tracked_posts,
        "playbooks": list(system.playbook_builder._playbooks.keys()),  # noqa: SLF001
        "watchlist_channels": watchlist_channels,
    }


async def _heartbeat_check(item_text: str) -> dict[str, Any]:
    system = get_agent_system()
    snapshot = _build_heartbeat_runtime_snapshot(system)
    if not _llm_is_available():
        return {
            "needs_action": False,
            "details": f"Runtime snapshot inspected without LLM: {json.dumps(snapshot, default=str)}",
        }

    prompt = "\n".join(
        [
            "Evaluate this Arka heartbeat checklist item against the runtime snapshot.",
            "Return JSON only with keys needs_action (boolean) and details (string).",
            f"Checklist item: {item_text}",
            f"Runtime snapshot: {json.dumps(snapshot, default=str)}",
        ]
    )
    try:
        response = await system.brain.complete(prompt, "decision_making", max_tokens=256)
        parsed = json.loads(response.content)
        if isinstance(parsed, dict):
            return {
                "needs_action": bool(parsed.get("needs_action", False)),
                "details": str(parsed.get("details", "")).strip(),
            }
        logger.warning("Heartbeat LLM returned non-object payload for '%s': %r", item_text, parsed)
    except Exception as exc:  # noqa: BLE001
        logger.warning("LLM heartbeat evaluation failed for '%s': %s", item_text, exc)

    return {
        "needs_action": False,
        "details": f"Runtime snapshot inspected; no deterministic action triggered. snapshot={json.dumps(snapshot, default=str)}",
    }


async def _heartbeat_action(item_text: str, details: str) -> str:
    logger.info("Heartbeat action requested for '%s': %s", item_text, details)
    return f"logged_action:{item_text}"


def get_agent_system() -> AgentSystem:
    if _system is None:
        raise RuntimeError("Agent system not bootstrapped")
    return _system


async def bootstrap_agent_system(
    *,
    knowledge_dir: str | Path | None = None,
    agent_id: str = _DEFAULT_AGENT_ID,
) -> AgentSystem:
    global _system
    if _system is not None:
        return _system
    async with _BOOTSTRAP_LOCK:
        if _system is not None:
            return _system

        brain = Brain()
        memory = MemoryManager.create_production(
            agent_id=agent_id,
            summarize_fn=lambda text: _summarize_with_runtime_brain(brain, text),
        )

        knowledge_path = Path(knowledge_dir) if knowledge_dir is not None else _DEFAULT_KNOWLEDGE_DIR
        memory.load_knowledge_from_files(str(knowledge_path))

        llm_adapter = lambda messages, tools=None: _orchestrator_llm_adapter(brain, messages, tools)
        orchestrator = AgentOrchestrator(
            llm_fn=llm_adapter,
            memory=memory,
            brain=brain,
        )
        heartbeat = HeartbeatChecker(
            checklist_path=str(knowledge_path / "HEARTBEAT.md"),
            check_fn=_heartbeat_check,
            action_fn=_heartbeat_action,
        )

        _system = AgentSystem(
            brain=brain,
            memory=memory,
            orchestrator=orchestrator,
            heartbeat=heartbeat,
            trend_analyzer=TrendAnalyzer(),
            performance_tracker=PerformanceTracker(),
            playbook_builder=PlaybookBuilder(),
            content_discovery=ContentDiscovery(),
            llm_adapter=llm_adapter,
            knowledge_dir=knowledge_path,
        )
    return _system


async def run_runtime_heartbeat() -> dict[str, Any]:
    system = await bootstrap_agent_system()
    result: HeartbeatResult = await system.heartbeat.run_heartbeat()
    summary = dict(result.summary)
    summary["items_checked"] = summary.get("total", 0)
    summary["actions_taken"] = getattr(result, "total_actions", summary.get("total_actions", 0))
    summary["duration"] = getattr(result, "duration", 0.0)
    return summary


def bootstrap_agent_runtime_for_worker() -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(bootstrap_agent_system())
        return

    loop.create_task(bootstrap_agent_system())
