import pytest

from core.agent import bootstrap as bootstrap_module
from core.analyzers.learning import PlaybookBuilder
from core.analyzers.performance import PerformanceTracker


@pytest.fixture(autouse=True)
def reset_bootstrap_state():
    previous = bootstrap_module._system
    bootstrap_module._system = None
    try:
        yield
    finally:
        bootstrap_module._system = previous


class TestSyncPlaybookToMemory:
    @pytest.mark.asyncio
    async def test_sync_playbook_to_memory_uses_runtime_memory_by_default(self):
        from core.agent.analyzer_bridge import sync_playbook_to_memory

        system = await bootstrap_module.bootstrap_agent_system(agent_id="bridge_default")
        builder = PlaybookBuilder()
        builder.add_post_data(
            "gaming",
            "clip",
            {"views": 1000, "likes": 200, "comments": 30, "shares": 20},
            hashtags=["fps", "gaming"],
            posting_hour=20,
        )
        builder.update_playbook("gaming")

        synced = await sync_playbook_to_memory(builder, niche_id="gaming")

        assert synced is True
        assert await system.memory.retrieve("niche:gaming:playbook") is not None
        assert await system.memory.retrieve("niche:gaming:top_hashtags") is not None
        assert await system.memory.retrieve("niche:gaming:best_times") is not None


class TestSyncPerformanceTrackerToMemory:
    @pytest.mark.asyncio
    async def test_sync_tracker_playbooks_to_memory_populates_shared_keys(self):
        from core.agent.analyzer_bridge import sync_tracker_playbooks_to_memory
        from core.agent.memory import MemoryManager

        memory = MemoryManager(agent_id="bridge_test")
        tracker = PerformanceTracker()
        builder = PlaybookBuilder()

        tracked = tracker.track_post(
            "post-1",
            "youtube",
            niche_id="history",
            content_type="ai_generated",
        )
        tracked.metrics = {"views": 2500, "likes": 250, "comments": 30, "shares": 20}
        tracked_two = tracker.track_post(
            "post-2",
            "youtube",
            niche_id="history",
            content_type="clip",
        )
        tracked_two.metrics = {"views": 1500, "likes": 120, "comments": 15, "shares": 10}

        synced_niches = await sync_tracker_playbooks_to_memory(
            tracker,
            builder,
            memory_manager=memory,
        )

        assert synced_niches == ["history"]
        assert await memory.retrieve("niche:history:playbook") is not None
        assert await memory.retrieve("niche:history:best_times") is not None
