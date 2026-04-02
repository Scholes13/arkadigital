"""Bridge analyzer outputs into the shared agent memory runtime."""

from __future__ import annotations

from typing import Any

from core.agent.bootstrap import get_agent_system
from core.agent.memory import MemoryManager
from core.analyzers.learning import PlaybookBuilder
from core.analyzers.performance import PerformanceTracker


async def sync_playbook_to_memory(
    playbook_builder: PlaybookBuilder,
    *,
    niche_id: str,
    memory_manager: MemoryManager | None = None,
) -> bool:
    memory = memory_manager or get_agent_system().memory
    playbook = playbook_builder.get_playbook(niche_id)
    if playbook is None:
        playbook = playbook_builder.update_playbook(niche_id)

    await memory.store(
        f"niche:{niche_id}:playbook",
        playbook.to_context(),
        context="playbook",
        shared=True,
    )

    if playbook.top_hashtags:
        await memory.store(
            f"niche:{niche_id}:top_hashtags",
            " ".join(f"#{tag.lstrip('#')}" for tag in playbook.top_hashtags),
            context="hashtags",
            shared=True,
        )

    if playbook.best_posting_hours:
        await memory.store(
            f"niche:{niche_id}:best_times",
            ", ".join(f"{hour}:00 UTC" for hour in playbook.best_posting_hours),
            context="posting_times",
            shared=True,
        )

    return True


async def sync_tracker_playbooks_to_memory(
    tracker: PerformanceTracker,
    playbook_builder: PlaybookBuilder,
    *,
    memory_manager: MemoryManager | None = None,
) -> list[str]:
    memory = memory_manager or get_agent_system().memory
    niches = sorted(niche for niche in tracker.stats().get("niches", []) if niche)
    synced: list[str] = []
    parent_niches: set[str] = set()

    for niche_id in niches:
        playbook_builder.clear_data(niche_id)
        parent_niche_id = tracker.parent_niche_id(niche_id)
        if parent_niche_id:
            playbook_builder._playbooks.pop(parent_niche_id, None)
            parent_niches.add(parent_niche_id)

    for niche_id in niches:
        for post in tracker.list_tracked(niche_id):
            playbook_builder.add_post_data(
                niche_id,
                post.content_type or "unknown",
                post.metrics,
                hashtags=[],
                posting_hour=post.published_at.hour,
            )
        playbook_builder.update_playbook(niche_id)
        await sync_playbook_to_memory(
            playbook_builder,
            niche_id=niche_id,
            memory_manager=memory,
        )
        synced.append(niche_id)

    for parent_niche_id in sorted(parent_niches):
        playbook_builder.update_playbook(parent_niche_id)
        await sync_playbook_to_memory(
            playbook_builder,
            niche_id=parent_niche_id,
            memory_manager=memory,
        )
        synced.append(parent_niche_id)

    return synced
