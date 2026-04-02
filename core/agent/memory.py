"""Agent Memory Manager — Redis + PostgreSQL + Knowledge tiers.

Provides three tiers:
  - Short-term: TTL-based cache (Redis in prod, in-memory for tests)
  - Long-term: Persistent key-value store (PostgreSQL via AgentMemory model,
    in-memory fallback for tests)
  - Knowledge: Pre-loaded prompt templates and configuration files

Integrates with:
  - ``shared.redis_client`` for short-term cache
  - ``shared.db.session`` + ``AgentMemory`` model for long-term persistence
  - ``ContextWindowManager`` for token-aware context assembly
  - ``ConversationHistory`` for multi-turn tracking

All operations are async for consistency with the rest of the stack.
"""

from __future__ import annotations

import json
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from core.agent.context_window import (
    ContextPriority,
    ContextWindowManager,
    ConversationHistory,
)

logger = logging.getLogger(__name__)


@dataclass
class MemoryEntry:
    """A single memory entry."""
    key: str
    value: str
    context: str = ""           # e.g. "playbook", "job", "system"
    created_at: float = 0.0
    expires_at: float | None = None  # Unix timestamp, None = never
    metadata: dict[str, Any] = field(default_factory=dict)


class MemoryManager:
    """Manages agent memory across three tiers with DB + Redis wiring.

    Each MemoryManager instance is scoped to an ``agent_id`` so that
    multiple agents (Clip Selector, Content Creator, Publishing Agent,
    Analytics Agent, Discovery Agent) never bleed data into each other.

    A special ``"shared"`` scope is available for cross-agent data
    (e.g. niche playbooks, hashtags) that every agent should see.

    Usage::

        clip_mem = MemoryManager(agent_id="clip_selector")
        creator_mem = MemoryManager(agent_id="content_creator")

        # Agent-scoped — only clip_selector sees this
        await clip_mem.store("current_result", "clip.mp4")

        # Shared across agents
        await clip_mem.store("niche:gaming:playbook", "FPS focus", context="playbook", shared=True)
        playbook = await creator_mem.retrieve("niche:gaming:playbook")  # works — shared scope
    """

    def __init__(
        self,
        redis_client: Any | None = None,
        db_session_factory: Any | None = None,
        context_window_tokens: int = 8000,
        agent_id: str = "default",
        max_long_term_entries: int = 10_000,
        summarize_fn: Any | None = None,
    ) -> None:
        """
        Args:
            redis_client: Async Redis client (from ``shared.redis_client``).
            db_session_factory: Async session factory (from ``shared.db.session``).
            context_window_tokens: Max token budget for context assembly.
                Set to the model's *input* token limit for best results.
            agent_id: Unique identifier for this agent to isolate memory.
            max_long_term_entries: Maximum entries in the in-memory long-term
                cache.  When exceeded, least-recently-used entries are evicted
                (they remain in PostgreSQL if persisted).
            summarize_fn: Optional async callable for LLM-powered conversation
                summarisation.  Signature: ``async (text: str) -> str``.
        """
        self._redis = redis_client
        self._db_session_factory = db_session_factory
        self._agent_id = agent_id
        self._max_long_term = max_long_term_entries
        # In-memory stores (used when Redis/DB not available)
        self._short_term: dict[str, MemoryEntry] = {}
        self._long_term: OrderedDict[str, MemoryEntry] = OrderedDict()
        self._knowledge: dict[str, str] = {}

        # Context window & conversation history
        self._context_window = ContextWindowManager(
            max_tokens=context_window_tokens,
        )
        self._summarize_fn = summarize_fn
        self._conversation = ConversationHistory(summarize_fn=summarize_fn)

    # -- properties ----------------------------------------------------------

    @property
    def agent_id(self) -> str:
        """The agent scope for this memory manager."""
        return self._agent_id

    @property
    def conversation(self) -> ConversationHistory:
        """Access the conversation history manager."""
        return self._conversation

    @property
    def context_window(self) -> ContextWindowManager:
        """Access the context window manager."""
        return self._context_window

    def set_context_budget(self, max_tokens: int, reserved_for_response: int | None = None) -> None:
        """Update the context window budget (e.g. when model is selected).

        Call this before :meth:`get_context_for_task` so the assembled
        context respects the model's actual input-token limit.
        """
        self._context_window.update_budget(max_tokens, reserved_for_response)

    # -- key scoping ---------------------------------------------------------

    def _scoped_key(self, key: str, shared: bool = False) -> str:
        """Return a namespaced key to prevent cross-agent bleeding.

        Shared keys use the ``shared:`` prefix so all agents can access
        niche playbooks, hashtags, best times, etc.

        Agent-private keys use ``agent:<agent_id>:`` prefix.
        """
        if shared or key.startswith("shared:"):
            return f"shared:{key.removeprefix('shared:')}"
        return f"agent:{self._agent_id}:{key}"

    def _redis_st_key(self, key: str, shared: bool = False) -> str:
        """Redis key for short-term storage with agent scoping."""
        scoped = self._scoped_key(key, shared=shared)
        return f"mem:st:{scoped}"

    # -- short-term (TTL cache) ----------------------------------------------

    async def store_short_term(
        self,
        key: str,
        value: str,
        ttl: int = 300,
        shared: bool = False,
        **metadata: Any,
    ) -> None:
        """Store a value with a TTL (seconds).

        Uses Redis if available, otherwise in-memory with manual TTL.

        Args:
            key: Storage key.
            value: Value to store.
            ttl: Time-to-live in seconds.
            shared: If True, visible to all agents. If False, scoped to this agent.
        """
        scoped = self._scoped_key(key, shared=shared)

        if self._redis:
            await self._redis.set(self._redis_st_key(key, shared=shared), value, ex=ttl)
            return

        entry = MemoryEntry(
            key=scoped,
            value=value,
            context="short_term",
            created_at=time.time(),
            expires_at=time.time() + ttl,
            metadata=metadata,
        )
        self._short_term[scoped] = entry

    async def get_short_term(self, key: str, shared: bool = False) -> str | None:
        """Retrieve a short-term value. Returns None if expired/missing.

        Args:
            key: Storage key.
            shared: If True, look in shared scope. If False, look in agent scope.
        """
        scoped = self._scoped_key(key, shared=shared)

        if self._redis:
            val = await self._redis.get(self._redis_st_key(key, shared=shared))
            if val is None:
                return None
            return val if isinstance(val, str) else val.decode()

        entry = self._short_term.get(scoped)
        if entry is None:
            return None
        if entry.expires_at and time.time() >= entry.expires_at:
            del self._short_term[scoped]
            return None
        return entry.value

    # -- long-term (persistent) ----------------------------------------------

    async def store(
        self,
        key: str,
        value: str,
        context: str = "",
        shared: bool = False,
        **metadata: Any,
    ) -> None:
        """Store a value in long-term memory (persistent).

        Writes to PostgreSQL via the AgentMemory model when a DB session
        factory is available, otherwise falls back to in-memory storage.

        Args:
            key: Storage key.
            value: Value to store.
            context: Context label (e.g. "playbook", "task_history").
            shared: If True, visible to all agents. If False, scoped to this agent.
        """
        scoped = self._scoped_key(key, shared=shared)

        entry = MemoryEntry(
            key=scoped,
            value=value,
            context=context,
            created_at=time.time(),
            metadata=metadata,
        )

        # Persist to DB if available
        if self._db_session_factory:
            await self._persist_to_db(scoped, value, context, metadata)

        self._long_term[scoped] = entry
        # Move to end (most recently used) for LRU tracking
        self._long_term.move_to_end(scoped)
        self._evict_long_term_if_needed()

    async def retrieve(self, key: str, shared: bool = False) -> str | None:
        """Retrieve from long-term memory.

        Checks agent-scoped memory first, then shared scope, then DB,
        then short-term as fallback.

        Args:
            key: Storage key.
            shared: If True, look only in shared scope.
        """
        scoped = self._scoped_key(key, shared=shared)

        # Try in-memory long-term first (exact scope)
        entry = self._long_term.get(scoped)
        if entry:
            self._long_term.move_to_end(scoped)  # LRU: mark as recently used
            return entry.value

        # If looking for agent-scoped key, also check shared scope
        if not shared:
            shared_key = self._scoped_key(key, shared=True)
            shared_entry = self._long_term.get(shared_key)
            if shared_entry:
                self._long_term.move_to_end(shared_key)  # LRU: mark as recently used
                return shared_entry.value

        # Try DB if available (exact scope first, then shared)
        if self._db_session_factory:
            db_value = await self._load_from_db(scoped)
            if db_value is not None:
                return db_value
            if not shared:
                shared_key = self._scoped_key(key, shared=True)
                db_value = await self._load_from_db(shared_key)
                if db_value is not None:
                    return db_value

        # Fallback to short-term (agent scope, then shared)
        val = await self.get_short_term(key, shared=shared)
        if val is not None:
            return val
        if not shared:
            return await self.get_short_term(key, shared=True)
        return None

    async def delete(self, key: str, shared: bool = False) -> bool:
        """Delete a key from long-term memory. Returns True if existed."""
        scoped = self._scoped_key(key, shared=shared)

        existed = scoped in self._long_term
        if existed:
            del self._long_term[scoped]

        # Also delete from DB
        if self._db_session_factory:
            db_deleted = await self._delete_from_db(scoped)
            existed = existed or db_deleted

        return existed

    async def list_by_context(self, context: str) -> list[MemoryEntry]:
        """List all long-term entries with a given context.

        Returns entries from both this agent's scope and shared scope.
        """
        agent_prefix = f"agent:{self._agent_id}:"
        shared_prefix = "shared:"

        results = [
            e for e in self._long_term.values()
            if e.context == context and (
                e.key.startswith(agent_prefix) or e.key.startswith(shared_prefix)
            )
        ]

        # Also check DB for entries not in memory
        if self._db_session_factory:
            db_entries = await self._list_from_db_by_context(context)
            existing_keys = {e.key for e in results}
            for entry in db_entries:
                if entry.key not in existing_keys and (
                    entry.key.startswith(agent_prefix)
                    or entry.key.startswith(shared_prefix)
                ):
                    results.append(entry)

        return results

    async def search(self, query: str) -> list[MemoryEntry]:
        """Simple keyword search across long-term keys and values.

        Only searches this agent's scope and shared scope.
        """
        q = query.lower()
        agent_prefix = f"agent:{self._agent_id}:"
        shared_prefix = "shared:"
        results = []
        for entry in self._long_term.values():
            if not (entry.key.startswith(agent_prefix) or entry.key.startswith(shared_prefix)):
                continue
            if q in entry.key.lower() or q in entry.value.lower():
                results.append(entry)
        # Also search DB if available
        if self._db_session_factory:
            db_results = await self._search_from_db(query)
            existing_keys = {e.key for e in results}
            for entry in db_results:
                if entry.key not in existing_keys and (
                    entry.key.startswith(agent_prefix) or entry.key.startswith(shared_prefix)
                ):
                    results.append(entry)

        return results

    async def semantic_search(
        self,
        query: str,
        top_k: int = 5,
        embed_fn: Any | None = None,
    ) -> list[MemoryEntry]:
        """Semantic similarity search across long-term memory.

        Uses an embedding function to compute cosine similarity between
        the query and stored memory entries.  Falls back to keyword
        :meth:`search` when no embedding function is available or the
        optional ``numpy`` dependency is missing.

        Only searches this agent's scope and shared scope.

        Args:
            query: Natural language search query.
            top_k: Maximum number of results to return.
            embed_fn: Async callable that takes a list of strings and returns
                a list of float vectors (embeddings).  Signature:
                ``async (texts: list[str]) -> list[list[float]]``.
                If ``None``, falls back to keyword search.

        Returns:
            List of MemoryEntry sorted by relevance (most similar first).
        """
        if embed_fn is None:
            return await self.search(query)

        agent_prefix = f"agent:{self._agent_id}:"
        shared_prefix = "shared:"

        # Collect entries in this agent's scope + shared scope
        candidates: list[MemoryEntry] = [
            e for e in self._long_term.values()
            if e.key.startswith(agent_prefix) or e.key.startswith(shared_prefix)
        ]

        # Also include DB entries if available
        if self._db_session_factory:
            db_candidates = await self._search_from_db("")
            existing_keys = {e.key for e in candidates}
            for entry in db_candidates:
                if entry.key not in existing_keys and (
                    entry.key.startswith(agent_prefix) or entry.key.startswith(shared_prefix)
                ):
                    candidates.append(entry)

        if not candidates:
            return []

        try:
            import numpy as np  # type: ignore[import-untyped]

            # Build texts for embedding: "key: value"
            texts = [f"{e.key}: {e.value}" for e in candidates]
            # Embed query + all candidate texts in one batch
            all_texts = [query] + texts
            embeddings = await embed_fn(all_texts)

            query_vec = np.array(embeddings[0], dtype=np.float32)
            candidate_vecs = np.array(embeddings[1:], dtype=np.float32)

            # Cosine similarity
            query_norm = np.linalg.norm(query_vec)
            if query_norm == 0:
                return await self.search(query)
            candidate_norms = np.linalg.norm(candidate_vecs, axis=1)
            # Avoid division by zero
            candidate_norms = np.where(candidate_norms == 0, 1e-10, candidate_norms)
            similarities = candidate_vecs @ query_vec / (candidate_norms * query_norm)

            # Sort by similarity descending, take top_k
            ranked_indices = np.argsort(-similarities)[:top_k]
            return [candidates[int(i)] for i in ranked_indices if similarities[int(i)] > 0.0]

        except ImportError:
            logger.warning(
                "numpy not available for semantic search — falling back to keyword search"
            )
            return await self.search(query)
        except Exception as exc:
            logger.warning("Semantic search failed: %s — falling back to keyword search", exc)
            return await self.search(query)

    # -- knowledge base (static context) -------------------------------------

    def load_knowledge(self, key: str, content: str) -> None:
        """Load a knowledge entry (prompt template, config, etc.)."""
        self._knowledge[key] = content

    def get_knowledge(self, key: str) -> str | None:
        """Get a knowledge entry."""
        return self._knowledge.get(key)

    def load_knowledge_from_files(self, directory: str) -> int:
        """Load all .md and .txt files from a directory as knowledge.

        Returns the count of files loaded.
        """
        import os
        count = 0
        if not os.path.isdir(directory):
            return 0
        for filename in os.listdir(directory):
            if filename.endswith((".md", ".txt")):
                filepath = os.path.join(directory, filename)
                with open(filepath, "r", encoding="utf-8") as f:
                    self._knowledge[filename] = f.read()
                count += 1
        return count

    # -- context assembly for tasks ------------------------------------------

    async def get_context_for_task(
        self,
        task_type: str,
        niche_id: str | None = None,
    ) -> str:
        """Build an assembled context string for a specific task.

        Uses the ContextWindowManager to respect token budgets.
        Combines relevant memory entries into a formatted context block
        for injection into the LLM system prompt.

        Niche data (playbooks, hashtags, best times) is always read from
        shared scope so all agents can access it.
        """
        self._context_window.clear()

        # Add niche playbook if available (HIGH priority) — SHARED scope
        if niche_id:
            playbook = await self.retrieve(f"niche:{niche_id}:playbook", shared=True)
            if playbook:
                self._context_window.add(
                    f"niche_playbook_{niche_id}",
                    f"## Niche Playbook ({niche_id})\n{playbook}",
                    ContextPriority.HIGH,
                )

            top_hashtags = await self.retrieve(f"niche:{niche_id}:top_hashtags", shared=True)
            if top_hashtags:
                self._context_window.add(
                    f"top_hashtags_{niche_id}",
                    f"## Top Hashtags\n{top_hashtags}",
                    ContextPriority.MEDIUM,
                )

            best_times = await self.retrieve(f"niche:{niche_id}:best_times", shared=True)
            if best_times:
                self._context_window.add(
                    f"best_times_{niche_id}",
                    f"## Best Posting Times\n{best_times}",
                    ContextPriority.MEDIUM,
                )

        # Add task-specific knowledge (MEDIUM priority)
        task_knowledge = self.get_knowledge(f"{task_type}.md")
        if task_knowledge:
            self._context_window.add(
                f"task_knowledge_{task_type}",
                f"## Task Guide\n{task_knowledge}",
                ContextPriority.MEDIUM,
            )

        # Add recent short-term context (MEDIUM priority) — AGENT scope
        current_job = await self.get_short_term("current_job")
        if current_job:
            self._context_window.add(
                "current_job",
                f"## Current Job\n{current_job}",
                ContextPriority.MEDIUM,
            )

        # Add conversation history (LOW priority) — per-agent
        # Add relevant persisted memory (task history, learned patterns) first
        if self._db_session_factory:
            # Search for task-relevant history
            search_query = f"{task_type} {niche_id or ''}"
            persisted_entries = await self._search_from_db(search_query)
            
            # Filter to agent + shared scope
            agent_prefix = f"agent:{self._agent_id}:"
            shared_prefix = "shared:"
            persisted_entries = [
                e for e in persisted_entries
                if e.key.startswith(agent_prefix) or e.key.startswith(shared_prefix)
            ]
            
            # Add learned patterns (MEDIUM priority, limit to 3)
            learned_count = 0
            for entry in persisted_entries:
                if entry.context == "learned" and learned_count < 3:
                    self._context_window.add(
                        f"learned_{entry.key}",
                        f"## Learned Pattern\n{entry.value}",
                        ContextPriority.MEDIUM,
                    )
                    learned_count += 1
            
            # Add task history (LOW priority, limit to 5)
            history_count = 0
            for entry in persisted_entries:
                if entry.context == "task_history" and history_count < 5:
                    self._context_window.add(
                        f"task_history_{entry.key}",
                        f"## Previous Task\n{entry.value}",
                        ContextPriority.LOW,
                    )
                    history_count += 1
        
        conv_context = self._conversation.get_context_string()
        if conv_context:
            self._context_window.add(
                "conversation_history",
                f"## Recent Conversation\n{conv_context}",
                ContextPriority.LOW,
            )

        return self._context_window.assemble()

    # -- LRU eviction --------------------------------------------------------

    def _evict_long_term_if_needed(self) -> int:
        """Evict least-recently-used entries from the in-memory long-term cache.

        Only the in-memory cache is affected — persisted entries in
        PostgreSQL are untouched and will be re-loaded on demand.

        Returns the number of evicted entries.
        """
        evicted = 0
        while len(self._long_term) > self._max_long_term:
            # popitem(last=False) removes the oldest (least recently used)
            evicted_key, _ = self._long_term.popitem(last=False)
            evicted += 1
            logger.debug("LRU evicted long-term memory key: %s", evicted_key)
        return evicted

    # -- cleanup -------------------------------------------------------------

    async def cleanup_expired(self) -> int:
        """Remove expired short-term entries for this agent. Returns count removed."""
        now = time.time()
        agent_prefix = f"agent:{self._agent_id}:"
        expired_keys = [
            k for k, e in self._short_term.items()
            if e.expires_at and now >= e.expires_at
            and k.startswith(agent_prefix)
        ]
        for k in expired_keys:
            del self._short_term[k]
        return len(expired_keys)

    def stats(self) -> dict[str, Any]:
        """Get memory stats."""
        return {
            "short_term_count": len(self._short_term),
            "long_term_count": len(self._long_term),
            "long_term_max": self._max_long_term,
            "long_term_usage_pct": round(
                len(self._long_term) / self._max_long_term * 100, 1
            ) if self._max_long_term else 0,
            "knowledge_count": len(self._knowledge),
            "conversation_turns": self._conversation.turn_count,
        }

    # -- conversation shortcuts ----------------------------------------------

    def add_user_message(self, content: str) -> None:
        """Record a user message in conversation history."""
        self._conversation.add_turn("user", content)

    def add_assistant_message(self, content: str) -> None:
        """Record an assistant response in conversation history."""
        self._conversation.add_turn("assistant", content)

    def add_observation(self, step_name: str, observation: str) -> None:
        """Record a tool observation in conversation history."""
        self._conversation.add_turn(
            "system",
            f"[Observation from {step_name}]: {observation}",
        )

    # -- DB persistence helpers ---------------------------------------------

    async def _persist_to_db(
        self,
        key: str,
        value: str,
        context: str,
        metadata: dict[str, Any],
    ) -> None:
        """Write/update a memory entry in PostgreSQL."""
        try:
            from apps.api.src.models.agent_memory import AgentMemory
            from sqlalchemy import select

            async with self._db_session_factory() as session:
                stmt = select(AgentMemory).where(AgentMemory.key == key)
                result = await session.execute(stmt)
                existing = result.scalar_one_or_none()

                if existing:
                    existing.value = value
                    existing.context = context
                    existing.metadata_json = json.dumps(metadata) if metadata else None
                else:
                    entry = AgentMemory(
                        key=key,
                        value=value,
                        context=context,
                        metadata_json=json.dumps(metadata) if metadata else None,
                    )
                    session.add(entry)

                await session.commit()
        except Exception as exc:
            logger.warning("Failed to persist memory to DB: %s", exc)

    async def _load_from_db(self, key: str) -> str | None:
        """Load a single memory entry from PostgreSQL."""
        try:
            from apps.api.src.models.agent_memory import AgentMemory
            from sqlalchemy import select

            async with self._db_session_factory() as session:
                stmt = select(AgentMemory).where(AgentMemory.key == key)
                result = await session.execute(stmt)
                row = result.scalar_one_or_none()
                if row:
                    # Cache in memory for faster subsequent access
                    self._long_term[key] = MemoryEntry(
                        key=key,
                        value=row.value,
                        context=row.context or "",
                    )
                    self._long_term.move_to_end(key)
                    self._evict_long_term_if_needed()
                    return row.value
        except Exception as exc:
            logger.warning("Failed to load memory from DB: %s", exc)
        return None

    async def _delete_from_db(self, key: str) -> bool:
        """Delete a memory entry from PostgreSQL."""
        try:
            from apps.api.src.models.agent_memory import AgentMemory
            from sqlalchemy import delete as sa_delete

            async with self._db_session_factory() as session:
                stmt = sa_delete(AgentMemory).where(AgentMemory.key == key)
                result = await session.execute(stmt)
                await session.commit()
                return result.rowcount > 0  # type: ignore[union-attr]
        except Exception as exc:
            logger.warning("Failed to delete memory from DB: %s", exc)
        return False

    async def _list_from_db_by_context(self, context: str) -> list[MemoryEntry]:
        """List memory entries from PostgreSQL by context."""
        try:
            from apps.api.src.models.agent_memory import AgentMemory
            from sqlalchemy import select

            async with self._db_session_factory() as session:
                stmt = select(AgentMemory).where(AgentMemory.context == context)
                result = await session.execute(stmt)
                rows = result.scalars().all()
                return [
                    MemoryEntry(
                        key=row.key,
                        value=row.value,
                        context=row.context or "",
                    )
                    for row in rows
                ]
        except Exception as exc:
            logger.warning("Failed to list memory from DB: %s", exc)
        return []

    async def _search_from_db(self, query: str) -> list[MemoryEntry]:
        """Search memory entries from PostgreSQL by keyword.

        Returns entries matching the query in key or value.
        """
        try:
            from apps.api.src.models.agent_memory import AgentMemory
            from sqlalchemy import select, or_

            async with self._db_session_factory() as session:
                q = query.lower()
                pattern = f"%{q.replace('%', r'\\%').replace('_', r'\\_')}%"
                # Search in key or value
                stmt = select(AgentMemory)
                if q:
                    stmt = stmt.where(
                        or_(
                            AgentMemory.key.ilike(pattern, escape="\\"),
                            AgentMemory.value.ilike(pattern, escape="\\"),
                        )
                    )
                result = await session.execute(stmt)
                rows = result.scalars().all()
                return [
                    MemoryEntry(
                        key=row.key,
                        value=row.value,
                        context=row.context or "",
                    )
                    for row in rows
                ]
        except Exception as exc:
            logger.warning("Failed to search memory from DB: %s", exc)
        return []
    # -- factory -------------------------------------------------------------

    @classmethod
    def create_production(
        cls,
        agent_id: str = "default",
        summarize_fn: Any | None = None,
        max_long_term_entries: int = 10_000,
    ) -> "MemoryManager":
        """Create a MemoryManager wired to real Redis + PostgreSQL.

        Imports ``shared.redis_client`` and ``shared.db.session`` at call
        time so the module stays importable without live services.

        Args:
            agent_id: Unique identifier for this agent to isolate memory.
            summarize_fn: Optional async callable for LLM-powered conversation
                summarisation.  Signature: ``async (text: str) -> str``.
            max_long_term_entries: Maximum in-memory long-term cache entries
                before LRU eviction kicks in.
        """
        try:
            from shared.redis_client import redis_client
        except Exception:
            redis_client = None  # type: ignore[assignment]
            logger.warning("Redis not available — using in-memory short-term cache")

        try:
            from shared.db.session import async_session
            db_factory = async_session
        except Exception:
            db_factory = None
            logger.warning("DB not available — using in-memory long-term store")

        return cls(
            redis_client=redis_client,
            db_session_factory=db_factory,
            agent_id=agent_id,
            max_long_term_entries=max_long_term_entries,
            summarize_fn=summarize_fn,
        )
