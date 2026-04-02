"""Token-aware Context Window Manager.

Manages the LLM context window budget so that injected context
(memory, conversation history, task knowledge) never exceeds the
model's token limit.

Uses a simple word-based estimator (1 token ≈ 0.75 words) to avoid
a hard dependency on ``tiktoken`` at runtime.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)

# Conservative estimator: 1 token ≈ 0.75 words (4 chars).
CHARS_PER_TOKEN = 4


class ContextPriority(str, Enum):
    """Priority levels for context blocks (higher = kept first)."""

    CRITICAL = "critical"  # system prompt, current task — never trimmed
    HIGH = "high"          # niche playbook, conversation summary
    MEDIUM = "medium"      # recent observations, task knowledge
    LOW = "low"            # old conversation turns, general knowledge

    def rank(self) -> int:
        return {
            ContextPriority.CRITICAL: 4,
            ContextPriority.HIGH: 3,
            ContextPriority.MEDIUM: 2,
            ContextPriority.LOW: 1,
        }[self]


@dataclass
class ContextBlock:
    """A labelled block of context text with priority."""

    label: str
    content: str
    priority: ContextPriority = ContextPriority.MEDIUM
    token_estimate: int = 0

    def __post_init__(self) -> None:
        if self.token_estimate == 0:
            self.token_estimate = estimate_tokens(self.content)


def estimate_tokens(text: str) -> int:
    """Estimate token count from text length (chars / 4)."""
    if not text:
        return 0
    return max(1, len(text) // CHARS_PER_TOKEN)


class ContextWindowManager:
    """Manages a token budget and assembles context blocks.

    The ``max_tokens`` should be set to the *input* token budget
    for the model being used.  Call :meth:`update_budget` when
    the target model changes (e.g. during fallback routing).

    Usage::

        cwm = ContextWindowManager(max_tokens=8000, reserved_for_response=2000)
        cwm.add("system_prompt", system_text, ContextPriority.CRITICAL)
        cwm.add("playbook", playbook_text, ContextPriority.HIGH)
        cwm.add("conversation", conv_text, ContextPriority.MEDIUM)
        cwm.add("old_memory", old_text, ContextPriority.LOW)

        assembled = cwm.assemble()  # fits within budget
    """

    def __init__(
        self,
        max_tokens: int = 8000,
        reserved_for_response: int = 2048,
    ) -> None:
        self._max_tokens = max_tokens
        self._reserved = reserved_for_response
        self._blocks: list[ContextBlock] = []

    @property
    def budget(self) -> int:
        """Available tokens for context (max - reserved for response)."""
        return self._max_tokens - self._reserved

    @property
    def max_tokens(self) -> int:
        """The configured max token budget."""
        return self._max_tokens

    def update_budget(self, max_tokens: int, reserved_for_response: int | None = None) -> None:
        """Update the token budget (e.g. when the target model changes).

        Existing blocks are kept — the next :meth:`assemble` will
        re-evaluate which blocks fit.
        """
        self._max_tokens = max_tokens
        if reserved_for_response is not None:
            self._reserved = reserved_for_response

    @property
    def total_estimated(self) -> int:
        """Total estimated tokens across all blocks."""
        return sum(b.token_estimate for b in self._blocks)

    @property
    def blocks(self) -> list[ContextBlock]:
        """All context blocks (read-only copy)."""
        return self._blocks.copy()

    def add(
        self,
        label: str,
        content: str,
        priority: ContextPriority = ContextPriority.MEDIUM,
    ) -> ContextBlock:
        """Add a context block."""
        block = ContextBlock(label=label, content=content, priority=priority)
        self._blocks.append(block)
        return block

    def clear(self) -> None:
        """Remove all context blocks."""
        self._blocks.clear()

    def assemble(self) -> str:
        """Assemble context blocks into a single string, respecting budget.

        Blocks are sorted by priority (highest first).  Lower-priority
        blocks are dropped or trimmed to fit within the token budget.

        Returns the assembled context string.
        """
        if not self._blocks:
            return ""

        budget = self.budget

        # Sort by priority descending, then insertion order
        sorted_blocks = sorted(
            self._blocks,
            key=lambda b: (-b.priority.rank(), self._blocks.index(b)),
        )

        selected: list[ContextBlock] = []
        used = 0

        for block in sorted_blocks:
            if used + block.token_estimate <= budget:
                selected.append(block)
                used += block.token_estimate
            elif block.priority == ContextPriority.CRITICAL:
                # Critical blocks are always included
                selected.append(block)
                used += block.token_estimate
            else:
                # Try to fit a trimmed version
                remaining = budget - used
                if remaining > 50:  # minimum useful context
                    trimmed_chars = remaining * CHARS_PER_TOKEN
                    trimmed_content = block.content[:trimmed_chars] + "\n[...trimmed]"
                    trimmed_block = ContextBlock(
                        label=block.label,
                        content=trimmed_content,
                        priority=block.priority,
                        token_estimate=remaining,
                    )
                    selected.append(trimmed_block)
                    used += remaining
                else:
                    logger.debug(
                        "Dropping context block '%s' (%d tokens) — budget full",
                        block.label,
                        block.token_estimate,
                    )
                break  # No more room

        # Reassemble in original insertion order
        original_order = {id(b): i for i, b in enumerate(self._blocks)}
        # For trimmed blocks, use the label to find original order
        def sort_key(b: ContextBlock) -> int:
            for orig in self._blocks:
                if orig.label == b.label:
                    return self._blocks.index(orig)
            return len(self._blocks)

        selected.sort(key=sort_key)

        parts = [b.content for b in selected]
        return "\n\n".join(parts)

    def stats(self) -> dict[str, Any]:
        """Return stats about the context window."""
        return {
            "max_tokens": self._max_tokens,
            "reserved_for_response": self._reserved,
            "budget": self.budget,
            "total_estimated": self.total_estimated,
            "block_count": len(self._blocks),
            "over_budget": self.total_estimated > self.budget,
            "blocks": [
                {
                    "label": b.label,
                    "priority": b.priority.value,
                    "tokens": b.token_estimate,
                }
                for b in self._blocks
            ],
        }


class ConversationHistory:
    """Sliding-window conversation history with auto-summarization.

    Keeps the most recent turns and summarises older ones to stay
    within a token budget.

    Supports an optional async ``summarize_fn`` for LLM-powered
    abstractive summaries.  When not provided, falls back to simple
    extractive summarisation (truncate to 200 chars per turn).

    Usage::

        history = ConversationHistory(max_turns=20, summary_threshold=15)
        history.add_turn("user", "What's trending in gaming?")
        history.add_turn("assistant", "Currently FPS games are trending...")
        messages = history.get_messages()

        # With LLM summarizer:
        async def my_summarizer(text: str) -> str:
            return await brain.complete(text, "general")
        history = ConversationHistory(summarize_fn=my_summarizer)
    """

    def __init__(
        self,
        max_turns: int = 20,
        summary_threshold: int = 15,
        max_tokens: int = 4000,
        summarize_fn: Callable[[str], Awaitable[str]] | None = None,
    ) -> None:
        """
        Args:
            max_turns: Maximum turns to keep in full.
            summary_threshold: When turns exceed this, older ones get summarised.
            max_tokens: Token budget for conversation context.
            summarize_fn: Optional async callable that takes a conversation
                text block and returns a concise summary string.  When set,
                :meth:`compress_with_llm` uses it for abstractive summaries
                instead of the default extractive approach.
        """
        self._max_turns = max_turns
        self._summary_threshold = summary_threshold
        self._max_tokens = max_tokens
        self._turns: list[dict[str, str]] = []
        self._summary: str = ""
        self._summarize_fn = summarize_fn
        # Pending turns waiting for async LLM summarisation
        self._pending_compression: bool = False

    @property
    def turns(self) -> list[dict[str, str]]:
        """All current turns."""
        return self._turns.copy()

    @property
    def summary(self) -> str:
        """The summary of older, evicted turns."""
        return self._summary

    @property
    def turn_count(self) -> int:
        return len(self._turns)

    def add_turn(self, role: str, content: str) -> None:
        """Add a conversation turn.

        If turns exceed the threshold, older turns are compressed
        into the summary.  Uses extractive compression synchronously.
        If an LLM summarize_fn is configured, call :meth:`compress_with_llm`
        separately for abstractive summarisation.
        """
        self._turns.append({"role": role, "content": content})

        if len(self._turns) > self._summary_threshold:
            self._compress()
            if self._summarize_fn is not None:
                self._pending_compression = True

    async def compress_with_llm(self) -> None:
        """Re-summarise the conversation summary using the LLM.

        Should be called periodically (e.g. before a planning step)
        when an ``summarize_fn`` is configured.  This upgrades the
        extractive summary produced by :meth:`_compress` into a
        concise abstractive summary.

        No-op if no ``summarize_fn`` was provided or no compression
        is pending.
        """
        if not self._summarize_fn or not self._pending_compression:
            return
        if not self._summary:
            self._pending_compression = False
            return

        try:
            prompt = (
                "Summarise the following conversation history into a concise "
                "paragraph. Keep key decisions, actions taken, results, and "
                "any important context. Be brief but complete.\n\n"
                f"{self._summary}"
            )
            self._summary = await self._summarize_fn(prompt)
            self._pending_compression = False
            logger.debug(
                "LLM conversation summary updated (%d chars)",
                len(self._summary),
            )
        except Exception as exc:
            logger.warning("LLM summarisation failed, keeping extractive summary: %s", exc)
            self._pending_compression = False

    def _compress(self) -> None:
        """Move older turns into the summary string.

        Keeps the most recent turns (at most ``summary_threshold``)
        and summarises the rest.
        """
        keep = min(self._summary_threshold, len(self._turns))
        to_summarise = self._turns[:-keep] if keep < len(self._turns) else []
        self._turns = self._turns[-keep:]

        # Build a simple extractive summary
        summary_parts = []
        if self._summary:
            summary_parts.append(self._summary)
        for turn in to_summarise:
            role = turn["role"]
            text = turn["content"][:200]
            summary_parts.append(f"[{role}]: {text}")

        self._summary = "\n".join(summary_parts)

        # Trim summary if too long
        max_summary_chars = self._max_tokens * CHARS_PER_TOKEN // 2
        if len(self._summary) > max_summary_chars:
            self._summary = self._summary[-max_summary_chars:]

    def get_messages(self) -> list[dict[str, str]]:
        """Get messages formatted for LLM, including summary context.

        Returns a list of message dicts with the summary (if any)
        prepended as a system message.
        """
        messages: list[dict[str, str]] = []
        if self._summary:
            messages.append({
                "role": "system",
                "content": f"Previous conversation summary:\n{self._summary}",
            })
        messages.extend(self._turns)
        return messages

    def get_context_string(self) -> str:
        """Get conversation history as a single context string."""
        parts: list[str] = []
        if self._summary:
            parts.append(f"[Summary of earlier conversation]\n{self._summary}")
        for turn in self._turns[-10:]:  # Last 10 turns max
            parts.append(f"[{turn['role']}]: {turn['content']}")
        return "\n".join(parts)

    def clear(self) -> None:
        """Clear all history."""
        self._turns.clear()
        self._summary = ""

    def stats(self) -> dict[str, Any]:
        """Return conversation history stats."""
        total_chars = sum(len(t["content"]) for t in self._turns)
        total_chars += len(self._summary)
        return {
            "turn_count": len(self._turns),
            "summary_length": len(self._summary),
            "estimated_tokens": estimate_tokens(
                self._summary + " ".join(t["content"] for t in self._turns)
            ),
            "has_summary": bool(self._summary),
        }
