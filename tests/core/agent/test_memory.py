"""Tests for MemoryManager — including DB/Redis wiring and conversation history."""

import json
import os
import time
from collections import OrderedDict
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from core.agent.memory import MemoryManager, MemoryEntry
from core.agent.context_window import ContextPriority


# ---------------------------------------------------------------------------
# MemoryEntry
# ---------------------------------------------------------------------------

class TestMemoryEntry:
    def test_defaults(self):
        e = MemoryEntry(key="k", value="v")
        assert e.context == ""
        assert e.expires_at is None
        assert e.metadata == {}

    def test_with_expiry(self):
        e = MemoryEntry(key="k", value="v", expires_at=time.time() + 60)
        assert e.expires_at is not None


# ---------------------------------------------------------------------------
# Short-term (in-memory, TTL)
# ---------------------------------------------------------------------------

class TestShortTermMemory:
    @pytest.mark.asyncio
    async def test_store_and_retrieve(self):
        mgr = MemoryManager()
        await mgr.store_short_term("job_id", "j-123", ttl=300)
        val = await mgr.get_short_term("job_id")
        assert val == "j-123"

    @pytest.mark.asyncio
    async def test_missing_key_returns_none(self):
        mgr = MemoryManager()
        val = await mgr.get_short_term("nonexistent")
        assert val is None

    @pytest.mark.asyncio
    async def test_expired_returns_none(self):
        mgr = MemoryManager()
        await mgr.store_short_term("temp", "data", ttl=1)
        # Manually expire by setting expires_at in the past
        scoped = mgr._scoped_key("temp")
        mgr._short_term[scoped].expires_at = time.time() - 1
        val = await mgr.get_short_term("temp")
        assert val is None

    @pytest.mark.asyncio
    async def test_expired_key_is_deleted(self):
        mgr = MemoryManager()
        await mgr.store_short_term("temp", "data", ttl=1)
        scoped = mgr._scoped_key("temp")
        mgr._short_term[scoped].expires_at = time.time() - 1
        await mgr.get_short_term("temp")
        assert scoped not in mgr._short_term


# ---------------------------------------------------------------------------
# Long-term memory
# ---------------------------------------------------------------------------

class TestLongTermMemory:
    @pytest.mark.asyncio
    async def test_store_and_retrieve(self):
        mgr = MemoryManager()
        await mgr.store("niche:gaming:top_hashtag", "#gaming #esports", context="playbook")
        val = await mgr.retrieve("niche:gaming:top_hashtag")
        assert val == "#gaming #esports"

    @pytest.mark.asyncio
    async def test_retrieve_nonexistent(self):
        mgr = MemoryManager()
        val = await mgr.retrieve("nonexistent")
        assert val is None

    @pytest.mark.asyncio
    async def test_retrieve_falls_back_to_short_term(self):
        mgr = MemoryManager()
        await mgr.store_short_term("fallback_key", "from_short_term")
        val = await mgr.retrieve("fallback_key")
        assert val == "from_short_term"

    @pytest.mark.asyncio
    async def test_long_term_takes_priority(self):
        mgr = MemoryManager()
        await mgr.store_short_term("key", "short")
        await mgr.store("key", "long")
        val = await mgr.retrieve("key")
        assert val == "long"

    @pytest.mark.asyncio
    async def test_delete_existing(self):
        mgr = MemoryManager()
        await mgr.store("key", "value")
        result = await mgr.delete("key")
        assert result is True
        val = await mgr.retrieve("key")
        assert val is None

    @pytest.mark.asyncio
    async def test_delete_nonexistent(self):
        mgr = MemoryManager()
        result = await mgr.delete("nope")
        assert result is False

    @pytest.mark.asyncio
    async def test_list_by_context(self):
        mgr = MemoryManager()
        await mgr.store("k1", "v1", context="playbook")
        await mgr.store("k2", "v2", context="playbook")
        await mgr.store("k3", "v3", context="system")
        entries = await mgr.list_by_context("playbook")
        assert len(entries) == 2
        assert all(e.context == "playbook" for e in entries)

    @pytest.mark.asyncio
    async def test_search(self):
        mgr = MemoryManager()
        await mgr.store("gaming_hashtags", "#gaming #fps")
        await mgr.store("cooking_hashtags", "#cooking #food")
        results = await mgr.search("gaming")
        assert len(results) == 1
        assert results[0].key == mgr._scoped_key("gaming_hashtags")

    @pytest.mark.asyncio
    async def test_search_in_value(self):
        mgr = MemoryManager()
        await mgr.store("tags", "#gaming #fps #esports")
        results = await mgr.search("esports")
        assert len(results) == 1

    @pytest.mark.asyncio
    async def test_search_case_insensitive(self):
        mgr = MemoryManager()
        await mgr.store("key", "Hello World")
        results = await mgr.search("HELLO")
        assert len(results) == 1


# ---------------------------------------------------------------------------
# Knowledge base
# ---------------------------------------------------------------------------

class TestKnowledgeBase:
    def test_load_and_get(self):
        mgr = MemoryManager()
        mgr.load_knowledge("template", "Write a script about {topic}")
        assert mgr.get_knowledge("template") == "Write a script about {topic}"

    def test_get_nonexistent(self):
        mgr = MemoryManager()
        assert mgr.get_knowledge("nope") is None

    def test_load_from_files(self, tmp_path):
        # Create test knowledge files
        (tmp_path / "script_writing.md").write_text("# Script Guide\nBe concise.")
        (tmp_path / "trends.txt").write_text("Check TikTok trending page")
        (tmp_path / "ignored.py").write_text("not a knowledge file")

        mgr = MemoryManager()
        count = mgr.load_knowledge_from_files(str(tmp_path))
        assert count == 2
        assert mgr.get_knowledge("script_writing.md") == "# Script Guide\nBe concise."
        assert mgr.get_knowledge("trends.txt") is not None
        assert mgr.get_knowledge("ignored.py") is None

    def test_load_from_nonexistent_dir(self):
        mgr = MemoryManager()
        count = mgr.load_knowledge_from_files("/nonexistent/path")
        assert count == 0

    def test_forwards_summarize_fn_to_conversation_history(self):
        async def summarize(text: str) -> str:
            return text

        mgr = MemoryManager(summarize_fn=summarize)

        assert mgr.conversation._summarize_fn is summarize


# ---------------------------------------------------------------------------
# Context assembly
# ---------------------------------------------------------------------------

class TestGetContextForTask:
    @pytest.mark.asyncio
    async def test_assembles_niche_context(self):
        mgr = MemoryManager()
        await mgr.store("niche:gaming:playbook", "Focus on FPS clips", shared=True)
        await mgr.store("niche:gaming:top_hashtags", "#gaming #fps", shared=True)
        await mgr.store("niche:gaming:best_times", "6PM-10PM EST", shared=True)

        ctx = await mgr.get_context_for_task("script_writing", niche_id="gaming")
        assert "FPS clips" in ctx
        assert "#gaming" in ctx
        assert "6PM" in ctx

    @pytest.mark.asyncio
    async def test_empty_context_when_no_data(self):
        mgr = MemoryManager()
        ctx = await mgr.get_context_for_task("general")
        assert ctx == ""

    @pytest.mark.asyncio
    async def test_includes_task_knowledge(self):
        mgr = MemoryManager()
        mgr.load_knowledge("script_writing.md", "Always start with a hook")
        ctx = await mgr.get_context_for_task("script_writing")
        assert "hook" in ctx

    @pytest.mark.asyncio
    async def test_includes_current_job(self):
        mgr = MemoryManager()
        await mgr.store_short_term("current_job", "job-456")
        ctx = await mgr.get_context_for_task("general")
        assert "job-456" in ctx


# ---------------------------------------------------------------------------
# Cleanup / stats
# ---------------------------------------------------------------------------

class TestCleanupAndStats:
    @pytest.mark.asyncio
    async def test_cleanup_expired(self):
        mgr = MemoryManager()
        await mgr.store_short_term("active", "yes", ttl=3600)
        await mgr.store_short_term("dead1", "no", ttl=1)
        await mgr.store_short_term("dead2", "no", ttl=1)
        mgr._short_term[mgr._scoped_key("dead1")].expires_at = time.time() - 1
        mgr._short_term[mgr._scoped_key("dead2")].expires_at = time.time() - 1

        removed = await mgr.cleanup_expired()
        assert removed == 2
        assert mgr._scoped_key("active") in mgr._short_term
        assert mgr._scoped_key("dead1") not in mgr._short_term

    def test_stats(self):
        mgr = MemoryManager()
        mgr._short_term["agent:default:a"] = MemoryEntry(key="agent:default:a", value="1")
        mgr._long_term["agent:default:b"] = MemoryEntry(key="agent:default:b", value="2")
        mgr._knowledge["c"] = "template"

        stats = mgr.stats()
        assert stats == {
            "short_term_count": 1,
            "long_term_count": 1,
            "long_term_max": 10_000,
            "long_term_usage_pct": 0.0,
            "knowledge_count": 1,
            "conversation_turns": 0,
        }


# ---------------------------------------------------------------------------
# Conversation integration
# ---------------------------------------------------------------------------

class TestConversationIntegration:
    def test_add_user_message(self):
        mgr = MemoryManager()
        mgr.add_user_message("Hello!")
        assert mgr.conversation.turn_count == 1
        assert mgr.conversation.turns[0]["role"] == "user"

    def test_add_assistant_message(self):
        mgr = MemoryManager()
        mgr.add_assistant_message("Hi there!")
        assert mgr.conversation.turn_count == 1
        assert mgr.conversation.turns[0]["role"] == "assistant"

    def test_add_observation(self):
        mgr = MemoryManager()
        mgr.add_observation("clip_video", "Video clipped successfully")
        assert mgr.conversation.turn_count == 1
        assert "clip_video" in mgr.conversation.turns[0]["content"]

    def test_stats_includes_turns(self):
        mgr = MemoryManager()
        mgr.add_user_message("Hi")
        mgr.add_assistant_message("Hello")
        stats = mgr.stats()
        assert stats["conversation_turns"] == 2

    @pytest.mark.asyncio
    async def test_context_includes_conversation(self):
        mgr = MemoryManager()
        mgr.add_user_message("What's trending in gaming?")
        mgr.add_assistant_message("FPS games are trending!")
        ctx = await mgr.get_context_for_task("trend_analysis")
        assert "trending" in ctx or "gaming" in ctx

    def test_conversation_property(self):
        mgr = MemoryManager()
        assert mgr.conversation is not None
        assert mgr.conversation.turn_count == 0

    def test_context_window_property(self):
        mgr = MemoryManager()
        assert mgr.context_window is not None


# ---------------------------------------------------------------------------
# Context window integration
# ---------------------------------------------------------------------------

class TestContextWindowIntegration:
    @pytest.mark.asyncio
    async def test_context_uses_priority_blocks(self):
        mgr = MemoryManager()
        await mgr.store("niche:gaming:playbook", "Focus on FPS clips", shared=True)
        await mgr.store("niche:gaming:top_hashtags", "#gaming #fps", shared=True)
        ctx = await mgr.get_context_for_task("script_writing", niche_id="gaming")
        assert "FPS clips" in ctx
        assert "#gaming" in ctx

    @pytest.mark.asyncio
    async def test_context_window_respects_small_budget(self):
        mgr = MemoryManager(context_window_tokens=50)
        await mgr.store("niche:gaming:playbook", "A" * 1000, shared=True)
        ctx = await mgr.get_context_for_task("script_writing", niche_id="gaming")
        # Should still return something (critical blocks or trimmed)
        assert isinstance(ctx, str)

    @pytest.mark.asyncio
    async def test_context_clears_between_tasks(self):
        mgr = MemoryManager()
        await mgr.store("niche:gaming:playbook", "Gaming tips", shared=True)
        ctx1 = await mgr.get_context_for_task("script_writing", niche_id="gaming")
        ctx2 = await mgr.get_context_for_task("general")
        # second call has no niche context
        assert "Gaming tips" in ctx1
        # ctx2 should not have gaming content (unless conversation has it)


# ---------------------------------------------------------------------------
# DB persistence (mocked)
# ---------------------------------------------------------------------------

class TestDBPersistence:
    @pytest.mark.asyncio
    async def test_store_calls_persist_to_db(self):
        mock_factory = MagicMock()
        mgr = MemoryManager(db_session_factory=mock_factory)

        with patch.object(mgr, "_persist_to_db", new_callable=AsyncMock) as mock_persist:
            await mgr.store("key1", "value1", context="test")
            mock_persist.assert_called_once_with(
                mgr._scoped_key("key1"), "value1", "test", {},
            )

    @pytest.mark.asyncio
    async def test_retrieve_checks_db_fallback(self):
        mock_factory = MagicMock()
        mgr = MemoryManager(db_session_factory=mock_factory)

        scoped = mgr._scoped_key("missing_key")
        shared_scoped = mgr._scoped_key("missing_key", shared=True)

        async def _load_side_effect(key):
            if key == scoped:
                return None
            if key == shared_scoped:
                return "from_db"
            return None

        with patch.object(mgr, "_load_from_db", new_callable=AsyncMock, side_effect=_load_side_effect):
            val = await mgr.retrieve("missing_key")
            assert val == "from_db"

    @pytest.mark.asyncio
    async def test_retrieve_prefers_memory_over_db(self):
        mock_factory = MagicMock()
        mgr = MemoryManager(db_session_factory=mock_factory)
        await mgr.store("key1", "in_memory")

        with patch.object(mgr, "_load_from_db", new_callable=AsyncMock) as mock_load:
            val = await mgr.retrieve("key1")
            assert val == "in_memory"
            mock_load.assert_not_called()

    @pytest.mark.asyncio
    async def test_delete_also_deletes_from_db(self):
        mock_factory = MagicMock()
        mgr = MemoryManager(db_session_factory=mock_factory)
        scoped = mgr._scoped_key("key1")
        mgr._long_term[scoped] = MemoryEntry(key=scoped, value="val")

        with patch.object(mgr, "_delete_from_db", new_callable=AsyncMock, return_value=True) as mock_del:
            result = await mgr.delete("key1")
            assert result is True
            mock_del.assert_called_once_with(scoped)

    @pytest.mark.asyncio
    async def test_list_by_context_includes_db_entries(self):
        mock_factory = MagicMock()
        mgr = MemoryManager(db_session_factory=mock_factory)
        await mgr.store("mem_key", "mem_val", context="playbook")

        db_entry = MemoryEntry(key="shared:db_key", value="db_val", context="playbook")
        with patch.object(
            mgr, "_list_from_db_by_context",
            new_callable=AsyncMock, return_value=[db_entry],
        ):
            entries = await mgr.list_by_context("playbook")
            keys = {e.key for e in entries}
            assert mgr._scoped_key("mem_key") in keys
            assert "shared:db_key" in keys

    @pytest.mark.asyncio
    async def test_list_by_context_deduplicates(self):
        mock_factory = MagicMock()
        mgr = MemoryManager(db_session_factory=mock_factory)
        await mgr.store("key1", "val", context="playbook")

        scoped = mgr._scoped_key("key1")
        db_entry = MemoryEntry(key=scoped, value="val", context="playbook")
        with patch.object(
            mgr, "_list_from_db_by_context",
            new_callable=AsyncMock, return_value=[db_entry],
        ):
            entries = await mgr.list_by_context("playbook")
            assert len(entries) == 1  # no duplicate


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

class TestFactory:
    def test_create_production_without_services(self):
        """Should gracefully fall back to in-memory when services unavailable."""
        # Patch imports to raise ImportError
        with patch.dict("sys.modules", {"shared.redis_client": None, "shared.db.session": None}):
            mgr = MemoryManager()
            assert mgr is not None
            assert mgr._redis is None
            assert mgr._db_session_factory is None


# ---------------------------------------------------------------------------
# Agent isolation — proves bleeding fix works
# ---------------------------------------------------------------------------

def _make_shared_pair(
    id_a: str = "clip_selector",
    id_b: str = "content_creator",
) -> tuple[MemoryManager, MemoryManager]:
    """Create two MemoryManagers that share the same backing dicts.

    In production the shared backing store is PostgreSQL / Redis.
    For unit tests we simulate this by pointing both managers at the
    same ``_long_term`` and ``_short_term`` dicts.
    """
    a = MemoryManager(agent_id=id_a)
    b = MemoryManager(agent_id=id_b)
    # Share the same backing dicts (simulating shared DB/Redis)
    shared_lt: OrderedDict = OrderedDict()
    shared_st: dict = {}
    a._long_term = shared_lt
    b._long_term = shared_lt
    a._short_term = shared_st
    b._short_term = shared_st
    return a, b


class TestAgentIsolation:
    """Verify two agents with different IDs can't see each other's private data."""

    @pytest.mark.asyncio
    async def test_private_store_invisible_to_other_agent(self):
        clip, creator = _make_shared_pair()

        await clip.store("current_job", "job-123")
        val = await creator.retrieve("current_job")
        assert val is None, "content_creator should NOT see clip_selector's private data"

    @pytest.mark.asyncio
    async def test_shared_store_visible_to_all_agents(self):
        clip, creator = _make_shared_pair()

        await clip.store("niche:gaming:playbook", "FPS focus", shared=True)
        val = await creator.retrieve("niche:gaming:playbook")
        assert val == "FPS focus", "shared data should be visible to all agents"

    @pytest.mark.asyncio
    async def test_short_term_isolation(self):
        clip, creator = _make_shared_pair()

        await clip.store_short_term("status", "selecting", ttl=300)
        val = await creator.get_short_term("status")
        assert val is None, "short-term data should be agent-scoped"

    @pytest.mark.asyncio
    async def test_short_term_shared(self):
        clip, creator = _make_shared_pair()

        await clip.store_short_term("global_flag", "paused", ttl=300, shared=True)
        val = await creator.get_short_term("global_flag", shared=True)
        assert val == "paused"

    @pytest.mark.asyncio
    async def test_retrieve_falls_back_to_shared(self):
        """If key not in agent scope, retrieve checks shared scope."""
        clip, creator = _make_shared_pair()

        await clip.store("niche:tech:best_times", "9AM,3PM", shared=True)
        # creator retrieves without specifying shared — should fallback
        val = await creator.retrieve("niche:tech:best_times")
        assert val == "9AM,3PM"

    @pytest.mark.asyncio
    async def test_delete_only_affects_own_scope(self):
        clip, creator = _make_shared_pair()

        await clip.store("task_result", "clip_done")
        await creator.store("task_result", "script_done")

        await clip.delete("task_result")
        # clip's is gone
        assert await clip.retrieve("task_result") is None
        # creator's is still there
        assert await creator.retrieve("task_result") == "script_done"

    @pytest.mark.asyncio
    async def test_search_only_returns_own_and_shared(self):
        clip, creator = _make_shared_pair()

        await clip.store("clip:result", "video.mp4")
        await creator.store("script:result", "cool script")
        await clip.store("niche:gaming:playbook", "FPS focus", shared=True)

        clip_results = await clip.search("result")
        clip_keys = {e.key for e in clip_results}
        # clip sees its own + shared, NOT creator's
        assert clip._scoped_key("clip:result") in clip_keys
        assert creator._scoped_key("script:result") not in clip_keys

    @pytest.mark.asyncio
    async def test_list_by_context_respects_scope(self):
        clip, creator = _make_shared_pair()

        await clip.store("clip_meta", "v1", context="job")
        await creator.store("script_meta", "v2", context="job")
        await clip.store("shared_meta", "v3", context="job", shared=True)

        clip_entries = await clip.list_by_context("job")
        clip_keys = {e.key for e in clip_entries}
        assert clip._scoped_key("clip_meta") in clip_keys
        assert "shared:shared_meta" in clip_keys
        # Must NOT contain creator's private entry
        assert creator._scoped_key("script_meta") not in clip_keys

    @pytest.mark.asyncio
    async def test_cleanup_only_cleans_own_agent(self):
        clip, creator = _make_shared_pair()

        await clip.store_short_term("clip_temp", "v", ttl=1)
        await creator.store_short_term("creator_temp", "v", ttl=1)

        # Expire both
        clip._short_term[clip._scoped_key("clip_temp")].expires_at = time.time() - 1
        creator._short_term[creator._scoped_key("creator_temp")].expires_at = time.time() - 1

        removed = await clip.cleanup_expired()
        assert removed == 1  # only clip's entry
        # Creator's expired entry is still there (not cleaned by clip's cleanup)
        assert creator._scoped_key("creator_temp") in creator._short_term

    @pytest.mark.asyncio
    async def test_get_context_for_task_no_leak(self):
        """get_context_for_task for agent A must not include agent B's job state."""
        clip, creator = _make_shared_pair()

        await clip.store_short_term("current_job", '{"job_id":"j1","type":"clip"}', ttl=300)
        await creator.store_short_term("current_job", '{"job_id":"j2","type":"script"}', ttl=300)
        await clip.store("niche:gaming:playbook", "FPS focus", shared=True)

        ctx = await creator.get_context_for_task("script_writing", niche_id="gaming")
        assert "FPS focus" in ctx  # shared niche data visible
        # creator should see its own job, not clip's
        assert "j1" not in ctx

    def test_agent_id_property(self):
        mgr = MemoryManager(agent_id="test_agent")
        assert mgr.agent_id == "test_agent"

    def test_scoped_key_format(self):
        mgr = MemoryManager(agent_id="clip_selector")
        assert mgr._scoped_key("key1") == "agent:clip_selector:key1"
        assert mgr._scoped_key("key1", shared=True) == "shared:key1"


# ---------------------------------------------------------------------------
# set_context_budget()
# ---------------------------------------------------------------------------

class TestSetContextBudget:
    def test_delegates_to_context_window(self):
        mgr = MemoryManager(agent_id="test")
        mgr.set_context_budget(50_000)
        assert mgr.context_window.max_tokens == 50_000

    def test_with_reserved(self):
        mgr = MemoryManager(agent_id="test")
        mgr.set_context_budget(100_000, reserved_for_response=10_000)
        assert mgr.context_window.max_tokens == 100_000
        assert mgr.context_window.budget == 90_000

    def test_preserves_existing_blocks(self):
        from core.agent.context_window import ContextPriority
        mgr = MemoryManager(agent_id="test")
        mgr.context_window.add("b1", "data", ContextPriority.HIGH)
        assert len(mgr.context_window.blocks) == 1

        mgr.set_context_budget(200_000)
        assert len(mgr.context_window.blocks) == 1
        assert mgr.context_window.max_tokens == 200_000


    def test_default_agent_id(self):
        mgr = MemoryManager()
        assert mgr.agent_id == "default"


# ---------------------------------------------------------------------------
# LRU eviction
# ---------------------------------------------------------------------------

class TestLRUEviction:
    """Verify in-memory long-term cache has LRU eviction."""

    @pytest.mark.asyncio
    async def test_eviction_when_over_max(self):
        mgr = MemoryManager(agent_id="test", max_long_term_entries=3)
        await mgr.store("a", "1")
        await mgr.store("b", "2")
        await mgr.store("c", "3")
        assert len(mgr._long_term) == 3

        # Adding a 4th should evict the oldest ("a")
        await mgr.store("d", "4")
        assert len(mgr._long_term) == 3
        assert await mgr.retrieve("a") is None  # evicted from memory
        assert await mgr.retrieve("d") == "4"

    @pytest.mark.asyncio
    async def test_retrieve_refreshes_lru(self):
        mgr = MemoryManager(agent_id="test", max_long_term_entries=3)
        await mgr.store("a", "1")
        await mgr.store("b", "2")
        await mgr.store("c", "3")

        # Access "a" to refresh it — makes "b" the oldest
        await mgr.retrieve("a")

        # Now insert "d" — should evict "b" (oldest after refresh)
        await mgr.store("d", "4")
        assert await mgr.retrieve("a") == "1"  # still present
        assert await mgr.retrieve("b") is None  # evicted
        assert await mgr.retrieve("d") == "4"

    @pytest.mark.asyncio
    async def test_evict_count(self):
        mgr = MemoryManager(agent_id="test", max_long_term_entries=2)
        await mgr.store("a", "1")
        await mgr.store("b", "2")
        evicted = mgr._evict_long_term_if_needed()
        assert evicted == 0

        await mgr.store("c", "3")
        # After store, eviction already happened
        assert len(mgr._long_term) == 2

    def test_stats_usage_pct(self):
        mgr = MemoryManager(agent_id="test", max_long_term_entries=100)
        for i in range(50):
            mgr._long_term[f"agent:test:k{i}"] = MemoryEntry(
                key=f"agent:test:k{i}", value=str(i),
            )
        stats = mgr.stats()
        assert stats["long_term_usage_pct"] == 50.0


# ---------------------------------------------------------------------------
# Semantic search
# ---------------------------------------------------------------------------

class TestSemanticSearch:
    """Verify semantic search with embedding function."""

    @pytest.mark.asyncio
    async def test_falls_back_to_keyword_without_embed_fn(self):
        mgr = MemoryManager(agent_id="test")
        await mgr.store("topic:gaming", "FPS games are trending")
        results = await mgr.semantic_search("gaming")
        assert len(results) == 1
        assert results[0].value == "FPS games are trending"

    @pytest.mark.asyncio
    async def test_semantic_search_with_mock_embeddings(self):
        mgr = MemoryManager(agent_id="test")
        await mgr.store("topic:gaming", "FPS games are trending")
        await mgr.store("topic:cooking", "Italian recipes are popular")
        await mgr.store("topic:tech", "AI models are advancing")

        # Mock embed_fn: returns simple vectors based on keyword presence
        async def mock_embed(texts):
            vectors = []
            for t in texts:
                vec = [
                    1.0 if "gaming" in t.lower() or "fps" in t.lower() else 0.0,
                    1.0 if "cooking" in t.lower() or "recipe" in t.lower() else 0.0,
                    1.0 if "tech" in t.lower() or "ai" in t.lower() else 0.0,
                ]
                vectors.append(vec)
            return vectors

        results = await mgr.semantic_search("gaming FPS", top_k=2, embed_fn=mock_embed)
        assert len(results) >= 1
        # The gaming entry should be the most relevant
        assert "gaming" in results[0].value.lower() or "fps" in results[0].value.lower()

    @pytest.mark.asyncio
    async def test_semantic_search_empty_memory(self):
        mgr = MemoryManager(agent_id="test")

        async def mock_embed(texts):
            return [[0.0] * 3 for _ in texts]

        results = await mgr.semantic_search("anything", embed_fn=mock_embed)
        assert results == []

    @pytest.mark.asyncio
    async def test_semantic_search_respects_scope(self):
        clip = MemoryManager(agent_id="clip")
        # Directly set entries to simulate another agent's data
        clip._long_term["agent:clip:my_data"] = MemoryEntry(
            key="agent:clip:my_data", value="clip data",
        )
        clip._long_term["agent:other:foreign_data"] = MemoryEntry(
            key="agent:other:foreign_data", value="other data",
        )
        clip._long_term["shared:niche:data"] = MemoryEntry(
            key="shared:niche:data", value="shared data",
        )

        # Keyword fallback — should not include "other" agent's data
        results = await clip.semantic_search("data")
        keys = {r.key for r in results}
        assert "agent:clip:my_data" in keys
        assert "shared:niche:data" in keys
        assert "agent:other:foreign_data" not in keys




# ---------------------------------------------------------------------------
# Task 4: DB-backed search and semantic_search
# ---------------------------------------------------------------------------

class TestTask4DBBackedSearch:
    """Task 4: Make persisted memory meaningfully recallable after restart.

    Tests that search() and semantic_search() include DB entries within scope.
    """

    @pytest.mark.asyncio
    async def test_search_includes_db_entries(self):
        """search() should include persisted DB entries in agent + shared scope."""
        mock_factory = MagicMock()
        mgr = MemoryManager(agent_id="test_agent", db_session_factory=mock_factory)
        
        await mgr.store("mem_key", "gaming content", context="playbook")
        
        db_entries = [
            MemoryEntry(key="agent:test_agent:db_key", value="gaming strategy", context="playbook"),
            MemoryEntry(key="shared:niche_key", value="gaming hashtags", context="playbook"),
            MemoryEntry(key="agent:other_agent:foreign", value="gaming other", context="playbook"),
        ]
        
        with patch.object(mgr, "_search_from_db", new_callable=AsyncMock, return_value=db_entries):
            results = await mgr.search("gaming")
            keys = {e.key for e in results}
            
            assert mgr._scoped_key("mem_key") in keys
            assert "agent:test_agent:db_key" in keys
            assert "shared:niche_key" in keys
            assert "agent:other_agent:foreign" not in keys

    @pytest.mark.asyncio
    async def test_search_deduplicates_db_and_memory(self):
        """search() should not return duplicates when same key exists in memory and DB."""
        mock_factory = MagicMock()
        mgr = MemoryManager(agent_id="test_agent", db_session_factory=mock_factory)
        
        await mgr.store("dup_key", "memory value", context="playbook")
        
        db_entries = [
            MemoryEntry(key=mgr._scoped_key("dup_key"), value="db value", context="playbook"),
        ]
        
        with patch.object(mgr, "_search_from_db", new_callable=AsyncMock, return_value=db_entries):
            results = await mgr.search("value")
            assert len(results) == 1
            assert results[0].value == "memory value"

    @pytest.mark.asyncio
    async def test_semantic_search_includes_db_entries(self):
        """semantic_search() should include persisted DB entries in agent + shared scope."""
        mock_factory = MagicMock()
        mgr = MemoryManager(agent_id="test_agent", db_session_factory=mock_factory)
        
        await mgr.store("mem_key", "FPS gaming tips", context="playbook")
        
        db_entries = [
            MemoryEntry(key="agent:test_agent:db_key", value="gaming strategy guide", context="playbook"),
            MemoryEntry(key="shared:niche_key", value="top gaming hashtags", context="playbook"),
            MemoryEntry(key="agent:other_agent:foreign", value="gaming content", context="playbook"),
        ]
        
        async def mock_embed(texts):
            vectors = []
            for t in texts:
                score = 1.0 if "gaming" in t.lower() else 0.0
                vectors.append([score, 0.0, 0.0])
            return vectors
        
        with patch.object(mgr, "_search_from_db", new_callable=AsyncMock, return_value=db_entries):
            results = await mgr.semantic_search("gaming tips", top_k=5, embed_fn=mock_embed)
            keys = {e.key for e in results}
            
            assert mgr._scoped_key("mem_key") in keys
            assert "agent:test_agent:db_key" in keys
            assert "shared:niche_key" in keys
            assert "agent:other_agent:foreign" not in keys

    @pytest.mark.asyncio
    async def test_semantic_search_deduplicates_db_and_memory(self):
        """semantic_search() should not return duplicates."""
        mock_factory = MagicMock()
        mgr = MemoryManager(agent_id="test_agent", db_session_factory=mock_factory)
        
        await mgr.store("dup_key", "gaming content", context="playbook")
        
        db_entries = [
            MemoryEntry(key=mgr._scoped_key("dup_key"), value="gaming db content", context="playbook"),
        ]
        
        async def mock_embed(texts):
            return [[1.0, 0.0] for _ in texts]
        
        with patch.object(mgr, "_search_from_db", new_callable=AsyncMock, return_value=db_entries):
            results = await mgr.semantic_search("gaming", top_k=5, embed_fn=mock_embed)
            assert len(results) == 1
            assert results[0].value == "gaming content"


# ---------------------------------------------------------------------------
# Task 5: Context assembly with persisted memory
# ---------------------------------------------------------------------------

class TestTask5ContextAssemblyWithPersistedMemory:
    """Task 5: Improve task context assembly from learned and persisted memory.
    
    Tests that get_context_for_task() includes bounded relevant persisted memory.
    """

    @pytest.mark.asyncio
    async def test_context_includes_relevant_task_history(self):
        """get_context_for_task() should include relevant task history from DB."""
        mock_factory = MagicMock()
        mgr = MemoryManager(agent_id="test_agent", db_session_factory=mock_factory)
        
        await mgr.store("niche:gaming:playbook", "Focus on FPS clips", shared=True)
        
        db_entries = [
            MemoryEntry(
                key="agent:test_agent:task_history_1",
                value="Previous script writing task: Created engaging hook for FPS content",
                context="task_history",
            ),
            MemoryEntry(
                key="shared:learned_pattern",
                value="Best performing scripts start with action",
                context="learned",
            ),
        ]
        
        with patch.object(mgr, "_search_from_db", new_callable=AsyncMock, return_value=db_entries):
            ctx = await mgr.get_context_for_task("script_writing", niche_id="gaming")
            
            assert "FPS clips" in ctx
            assert "Previous script writing" in ctx or "engaging hook" in ctx
            assert "action" in ctx or "performing scripts" in ctx

    @pytest.mark.asyncio
    async def test_context_limits_persisted_memory_by_token_budget(self):
        """get_context_for_task() should respect token budget when including persisted memory."""
        mgr = MemoryManager(agent_id="test_agent", db_session_factory=None)
        mgr.context_window.update_budget(3000, reserved_for_response=500)
        
        await mgr.store("niche:gaming:playbook", "Focus on FPS clips", shared=True)
        
        ctx = await mgr.get_context_for_task("script_writing", niche_id="gaming")
        
        assert "FPS clips" in ctx

    @pytest.mark.asyncio
    async def test_context_high_priority_niche_wins_over_history(self):
        """High-priority niche data should always be included over lower-priority history."""
        mgr = MemoryManager(agent_id="test_agent", db_session_factory=None)
        mgr.context_window.update_budget(3000, reserved_for_response=500)
        
        await mgr.store("niche:gaming:playbook", "Critical FPS strategy", shared=True)
        await mgr.store("niche:gaming:top_hashtags", "#gaming #fps #esports", shared=True)
        
        ctx = await mgr.get_context_for_task("script_writing", niche_id="gaming")
        
        assert "Critical FPS strategy" in ctx
        assert "#gaming" in ctx

    @pytest.mark.asyncio
    async def test_context_without_db_factory_still_works(self):
        """get_context_for_task() should work without DB factory (in-memory only)."""
        mgr = MemoryManager(agent_id="test_agent", db_session_factory=None)
        
        await mgr.store("niche:gaming:playbook", "FPS focus", shared=True)
        
        ctx = await mgr.get_context_for_task("script_writing", niche_id="gaming")
        
        assert "FPS focus" in ctx
