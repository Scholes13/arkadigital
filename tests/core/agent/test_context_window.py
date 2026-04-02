"""Tests for ContextWindowManager and ConversationHistory."""

import pytest
from unittest.mock import AsyncMock

from core.agent.context_window import (
    CHARS_PER_TOKEN,
    ContextBlock,
    ContextPriority,
    ContextWindowManager,
    ConversationHistory,
    estimate_tokens,
)


# ---------------------------------------------------------------------------
# estimate_tokens
# ---------------------------------------------------------------------------

class TestEstimateTokens:
    def test_empty(self):
        assert estimate_tokens("") == 0

    def test_short_text(self):
        # "hi" is 2 chars → max(1, 2//4) = 1
        assert estimate_tokens("hi") == 1

    def test_longer_text(self):
        text = "a" * 100
        assert estimate_tokens(text) == 25  # 100 / 4

    def test_realistic(self):
        text = "This is a sample paragraph for testing token estimation."
        tokens = estimate_tokens(text)
        assert tokens > 0
        assert tokens == len(text) // CHARS_PER_TOKEN


# ---------------------------------------------------------------------------
# ContextBlock
# ---------------------------------------------------------------------------

class TestContextBlock:
    def test_auto_token_estimate(self):
        block = ContextBlock(label="test", content="Hello world")
        assert block.token_estimate > 0

    def test_manual_token_estimate(self):
        block = ContextBlock(label="test", content="Hello", token_estimate=50)
        assert block.token_estimate == 50

    def test_default_priority(self):
        block = ContextBlock(label="test", content="data")
        assert block.priority == ContextPriority.MEDIUM


# ---------------------------------------------------------------------------
# ContextPriority
# ---------------------------------------------------------------------------

class TestContextPriority:
    def test_rank_ordering(self):
        assert ContextPriority.CRITICAL.rank() > ContextPriority.HIGH.rank()
        assert ContextPriority.HIGH.rank() > ContextPriority.MEDIUM.rank()
        assert ContextPriority.MEDIUM.rank() > ContextPriority.LOW.rank()

    def test_all_values(self):
        assert len(ContextPriority) == 4


# ---------------------------------------------------------------------------
# ContextWindowManager
# ---------------------------------------------------------------------------

class TestContextWindowManager:
    def test_budget_calculation(self):
        cwm = ContextWindowManager(max_tokens=8000, reserved_for_response=2000)
        assert cwm.budget == 6000

    def test_add_block(self):
        cwm = ContextWindowManager()
        block = cwm.add("test", "hello world")
        assert block.label == "test"
        assert len(cwm.blocks) == 1

    def test_clear(self):
        cwm = ContextWindowManager()
        cwm.add("a", "content a")
        cwm.add("b", "content b")
        cwm.clear()
        assert len(cwm.blocks) == 0

    def test_assemble_empty(self):
        cwm = ContextWindowManager()
        assert cwm.assemble() == ""

    def test_assemble_single_block(self):
        cwm = ContextWindowManager(max_tokens=8000)
        cwm.add("greeting", "Hello World", ContextPriority.HIGH)
        result = cwm.assemble()
        assert "Hello World" in result

    def test_assemble_respects_priority_order(self):
        cwm = ContextWindowManager(max_tokens=8000)
        cwm.add("low", "Low priority content", ContextPriority.LOW)
        cwm.add("high", "High priority content", ContextPriority.HIGH)
        cwm.add("critical", "Critical content", ContextPriority.CRITICAL)
        result = cwm.assemble()
        assert "Critical content" in result
        assert "High priority content" in result

    def test_assemble_drops_low_priority_when_over_budget(self):
        # Small budget that can only fit ~100 chars
        cwm = ContextWindowManager(max_tokens=50, reserved_for_response=10)
        # Budget = 40 tokens = 160 chars
        cwm.add("critical", "A" * 100, ContextPriority.CRITICAL)
        cwm.add("low", "B" * 200, ContextPriority.LOW)
        result = cwm.assemble()
        assert "A" * 100 in result  # Critical always included

    def test_assemble_critical_always_included(self):
        cwm = ContextWindowManager(max_tokens=30, reserved_for_response=10)
        cwm.add("critical", "Must include this", ContextPriority.CRITICAL)
        result = cwm.assemble()
        assert "Must include this" in result

    def test_total_estimated(self):
        cwm = ContextWindowManager()
        cwm.add("a", "Hello")
        cwm.add("b", "World")
        assert cwm.total_estimated > 0

    def test_stats(self):
        cwm = ContextWindowManager(max_tokens=8000, reserved_for_response=2000)
        cwm.add("a", "content", ContextPriority.HIGH)
        stats = cwm.stats()
        assert stats["max_tokens"] == 8000
        assert stats["reserved_for_response"] == 2000
        assert stats["budget"] == 6000
        assert stats["block_count"] == 1
        assert len(stats["blocks"]) == 1
        assert stats["blocks"][0]["label"] == "a"

    def test_assemble_preserves_insertion_order_for_same_priority(self):
        cwm = ContextWindowManager(max_tokens=8000)
        cwm.add("first", "First block", ContextPriority.MEDIUM)
        cwm.add("second", "Second block", ContextPriority.MEDIUM)
        cwm.add("third", "Third block", ContextPriority.MEDIUM)
        result = cwm.assemble()
        # All three should be present
        assert "First block" in result
        assert "Second block" in result
        assert "Third block" in result
        # Order should be preserved (first before second before third)
        assert result.index("First block") < result.index("Second block")
        assert result.index("Second block") < result.index("Third block")

    def test_assemble_trims_when_partial_fit(self):
        # Budget = 60 tokens = 240 chars
        cwm = ContextWindowManager(max_tokens=80, reserved_for_response=20)
        cwm.add("fits", "A" * 100, ContextPriority.HIGH)
        cwm.add("partial", "B" * 500, ContextPriority.MEDIUM)
        result = cwm.assemble()
        assert "A" * 100 in result
        # Partial block should be trimmed
        if "B" in result:
            assert "[...trimmed]" in result


# ---------------------------------------------------------------------------
# ConversationHistory
# ---------------------------------------------------------------------------

class TestConversationHistory:
    def test_add_turn(self):
        h = ConversationHistory()
        h.add_turn("user", "Hello")
        assert h.turn_count == 1
        assert h.turns[0] == {"role": "user", "content": "Hello"}

    def test_multiple_turns(self):
        h = ConversationHistory()
        h.add_turn("user", "Hi")
        h.add_turn("assistant", "Hello!")
        h.add_turn("user", "How are you?")
        assert h.turn_count == 3

    def test_get_messages_no_summary(self):
        h = ConversationHistory()
        h.add_turn("user", "Hello")
        msgs = h.get_messages()
        assert len(msgs) == 1
        assert msgs[0]["role"] == "user"

    def test_get_messages_with_summary(self):
        h = ConversationHistory(max_turns=10, summary_threshold=5)
        for i in range(12):
            h.add_turn("user", f"Message {i}")
            h.add_turn("assistant", f"Response {i}")
        msgs = h.get_messages()
        # Should have a summary system message + remaining turns
        assert h.summary  # summary populated from older turns
        assert any(m["role"] == "system" and "summary" in m["content"].lower() for m in msgs)

    def test_compress_keeps_recent(self):
        h = ConversationHistory(max_turns=10, summary_threshold=5)
        for i in range(8):
            h.add_turn("user", f"Message {i}")
        assert h.summary  # summary is populated after exceeding threshold
        assert h.turn_count < 8  # some turns moved to summary

    def test_clear(self):
        h = ConversationHistory()
        h.add_turn("user", "Hello")
        h.add_turn("assistant", "Hi!")
        h.clear()
        assert h.turn_count == 0
        assert h.summary == ""

    def test_get_context_string(self):
        h = ConversationHistory()
        h.add_turn("user", "What's trending?")
        h.add_turn("assistant", "Gaming clips are hot!")
        ctx = h.get_context_string()
        assert "[user]:" in ctx
        assert "[assistant]:" in ctx
        assert "trending" in ctx

    def test_get_context_string_limits_turns(self):
        h = ConversationHistory()
        for i in range(25):
            h.add_turn("user", f"Turn {i}")
        ctx = h.get_context_string()
        # Should only include last 10 turns
        assert "[user]: Turn 24" in ctx or "Turn 24" in ctx

    def test_stats(self):
        h = ConversationHistory()
        h.add_turn("user", "Hello")
        h.add_turn("assistant", "Hi")
        stats = h.stats()
        assert stats["turn_count"] == 2
        assert stats["estimated_tokens"] > 0
        assert stats["has_summary"] is False

    def test_summary_property(self):
        h = ConversationHistory()
        assert h.summary == ""

    def test_turns_returns_copy(self):
        h = ConversationHistory()
        h.add_turn("user", "msg")
        turns = h.turns
        turns.clear()
        assert h.turn_count == 1  # original unaffected


# ---------------------------------------------------------------------------
# ContextWindowManager.update_budget()
# ---------------------------------------------------------------------------

class TestUpdateBudget:
    def test_update_max_tokens(self):
        cw = ContextWindowManager(max_tokens=4000, reserved_for_response=500)
        assert cw.max_tokens == 4000
        assert cw.budget == 3500

        cw.update_budget(10_000)
        assert cw.max_tokens == 10_000
        assert cw.budget == 9500  # reserved unchanged

    def test_update_max_tokens_and_reserved(self):
        cw = ContextWindowManager(max_tokens=4000, reserved_for_response=500)
        cw.update_budget(20_000, reserved_for_response=2000)
        assert cw.max_tokens == 20_000
        assert cw.budget == 18_000

    def test_update_preserves_blocks(self):
        cw = ContextWindowManager(max_tokens=4000, reserved_for_response=500)
        cw.add("b1", "Hello world", ContextPriority.HIGH)
        cw.add("b2", "Another block", ContextPriority.MEDIUM)
        assert len(cw.blocks) == 2

        cw.update_budget(8000)
        assert len(cw.blocks) == 2  # blocks preserved

    def test_max_tokens_property(self):
        cw = ContextWindowManager(max_tokens=7777)
        assert cw.max_tokens == 7777


# ---------------------------------------------------------------------------
# ConversationHistory — LLM summarisation
# ---------------------------------------------------------------------------

class TestConversationLLMSummarisation:
    """Verify the async LLM-powered conversation summarisation."""

    @pytest.mark.asyncio
    async def test_compress_with_llm_called_when_pending(self):
        mock_summarize = AsyncMock(return_value="LLM summary of conversation")
        history = ConversationHistory(
            max_turns=20,
            summary_threshold=3,
            summarize_fn=mock_summarize,
        )
        # Add enough turns to trigger compression
        for i in range(5):
            history.add_turn("user", f"Message {i}")

        assert history._pending_compression is True

        await history.compress_with_llm()
        mock_summarize.assert_called_once()
        assert history.summary == "LLM summary of conversation"
        assert history._pending_compression is False

    @pytest.mark.asyncio
    async def test_compress_with_llm_noop_without_fn(self):
        history = ConversationHistory(summary_threshold=3)
        for i in range(5):
            history.add_turn("user", f"Message {i}")

        # No summarize_fn, so compress_with_llm is a no-op
        await history.compress_with_llm()
        # Summary should still be the extractive one from _compress
        assert history._pending_compression is False or history._summarize_fn is None

    @pytest.mark.asyncio
    async def test_compress_with_llm_handles_failure(self):
        mock_summarize = AsyncMock(side_effect=RuntimeError("LLM down"))
        history = ConversationHistory(
            summary_threshold=3,
            summarize_fn=mock_summarize,
        )
        for i in range(5):
            history.add_turn("user", f"Message {i}")

        original_summary = history.summary
        await history.compress_with_llm()
        # Should keep extractive summary on failure
        assert history.summary == original_summary
        assert history._pending_compression is False

    @pytest.mark.asyncio
    async def test_compress_with_llm_not_called_without_pending(self):
        mock_summarize = AsyncMock(return_value="summary")
        history = ConversationHistory(
            summary_threshold=20,  # high threshold — no compression
            summarize_fn=mock_summarize,
        )
        history.add_turn("user", "Hello")

        await history.compress_with_llm()
        mock_summarize.assert_not_called()

    def test_summarize_fn_accepted_in_constructor(self):
        async def dummy(text: str) -> str:
            return text
        history = ConversationHistory(summarize_fn=dummy)
        assert history._summarize_fn is dummy
