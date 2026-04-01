# Agent System Runtime Closure Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the runtime wiring gaps in Arka's backend agent system so heartbeat, orchestrator, memory recall, analyzer feedback, and production bootstrap all work together end-to-end.

**Architecture:** Keep the existing `core/agent/` modules, but add a small composition root and wire runtime entrypoints to it. Prefer targeted changes over broad refactors, and preserve the current backend ownership boundary.

**Tech Stack:** Python 3.13, FastAPI lifespan, Celery worker init hooks, SQLAlchemy async sessions, existing `Brain`/`MemoryManager`/`HeartbeatChecker`/analyzer modules, pytest.

---

## Chunk 1: Runtime Bootstrap And Heartbeat Wiring

### Task 1: Add production bootstrap for the agent system

**Files:**
- Create: `core/agent/bootstrap.py`
- Modify: `core/agent/__init__.py`
- Modify: `apps/api/src/main.py`
- Modify: `core/workers/celery_app.py`
- Test: `tests/core/agent/test_bootstrap.py`

- [ ] **Step 1: Write the failing bootstrap tests**
- [ ] **Step 2: Run the focused bootstrap tests and verify they fail**
- [ ] **Step 3: Implement `bootstrap_agent_system()` and `get_agent_system()` with a cached runtime container**
- [ ] **Step 3.1: Add an explicit note in `bootstrap.py` that the cached runtime is process-local, not cross-process**
- [ ] **Step 4: Wire FastAPI lifespan startup to bootstrap the agent system**
- [ ] **Step 5: Wire Celery worker process init to bootstrap the agent system**
- [ ] **Step 5.1: Register and verify the Celery worker init hook used for bootstrap**
- [ ] **Step 6: Run the focused bootstrap tests and verify they pass**

### Task 2: Replace heartbeat no-op defaults with real runtime wiring

**Files:**
- Modify: `core/workers/analytics_worker.py`
- Modify: `core/agent/heartbeat.py`
- Test: `tests/core/workers/test_workers.py`
- Test: `tests/core/agent/test_heartbeat.py`

- [ ] **Step 1: Write failing tests for default heartbeat execution through the bootstrapped runtime**
- [ ] **Step 2: Run the focused heartbeat tests and verify they fail for the current no-op behavior**
- [ ] **Step 3: Implement runtime-backed default heartbeat resolution in `analytics_worker.py` by resolving the bootstrapped `HeartbeatChecker` when no override function is supplied**
- [ ] **Step 4: Keep task failures explicit when heartbeat execution raises**
- [ ] **Step 4.1: Add a focused test proving bootstrap or heartbeat exceptions return `success=False`**
- [ ] **Step 5: Run the focused heartbeat tests and verify they pass**

## Chunk 2: Orchestrator And Memory Loop Closure

### Task 3: Add a stable `Brain` adapter for the orchestrator

**Files:**
- Modify: `core/agent/bootstrap.py`
- Modify: `core/agent/orchestrator.py`
- Test: `tests/core/agent/test_orchestrator.py`

- [ ] **Step 1: Write failing tests that prove the orchestrator can execute through a bootstrapped `Brain` adapter**
- [ ] **Step 2: Run the focused orchestrator tests and verify they fail**
- [ ] **Step 3: Implement the adapter that maps orchestrator message calls to `Brain.complete_multi_turn(...)`**
- [ ] **Step 4: Keep tool-call handling compatible with existing orchestrator expectations**
- [ ] **Step 5: Run the focused orchestrator tests and verify they pass**

### Task 4: Make persisted memory meaningfully recallable after restart

**Files:**
- Modify: `core/agent/memory.py`
- Test: `tests/core/agent/test_memory.py`

- [ ] **Step 1: Write failing tests for DB-backed `search()` and `semantic_search()` fallback behavior**
- [ ] **Step 2: Run the focused memory tests and verify they fail**
- [ ] **Step 3: Extend memory search APIs to include persisted DB entries within scope rules using a bounded DB fallback**
- [ ] **Step 4: Keep search bounded to agent-private plus shared scope**
- [ ] **Step 4.1: Avoid duplicate/stale cache writes when DB-backed retrieval races with existing in-memory entries**
- [ ] **Step 5: Run the focused memory tests and verify they pass**

### Task 5: Improve task context assembly from learned and persisted memory

**Files:**
- Modify: `core/agent/memory.py`
- Test: `tests/core/agent/test_memory.py`

- [ ] **Step 1: Write failing tests for injecting selected learned/task-history context into task assembly**
- [ ] **Step 2: Run the focused context assembly tests and verify they fail**
- [ ] **Step 3: Add bounded inclusion of relevant persisted memory into `get_context_for_task()`**
- [ ] **Step 4: Ensure high-priority niche data still wins over lower-priority history**
- [ ] **Step 5: Run the focused context assembly tests and verify they pass**

## Chunk 3: Analyzer Feedback And Graceful Degradation

### Task 6: Bridge analyzer outputs into shared memory

**Files:**
- Create: `core/agent/analyzer_bridge.py`
- Modify: `core/workers/analytics_worker.py`
- Test: `tests/core/agent/test_analyzer_bridge.py`
- Test: `tests/core/workers/test_workers.py`

- [ ] **Step 1: Write failing tests for syncing playbook/performance outputs into shared memory**
- [ ] **Step 2: Run the focused analyzer bridge tests and verify they fail**
- [ ] **Step 3: Implement the analyzer-to-memory bridge with existing niche key conventions**
- [ ] **Step 3.1: Reuse `get_agent_system().memory` by default so shared-scope writes hit the bootstrapped runtime memory instance**
- [ ] **Step 4: Invoke the bridge from analytics paths where the learned data becomes available**
- [ ] **Step 5: Run the focused analyzer bridge tests and verify they pass**

### Task 7: Reduce silent degradation in educational shorts brain usage

**Files:**
- Modify: `core/agent/educational_shorts_agent.py`
- Test: `tests/core/agent/test_educational_shorts_agent.py`

- [ ] **Step 1: Write failing tests that require logged/observable degradation when the brain path fails**
- [ ] **Step 2: Run the focused educational agent tests and verify they fail**
- [ ] **Step 3: Replace bare exception swallowing with explicit logging while preserving fallback output**
- [ ] **Step 4: Run the focused educational agent tests and verify they pass**

## Chunk 4: Integration Verification

### Task 8: Run focused backend verification and capture residual risk

**Files:**
- Modify: `docs/exec_plans.md`

- [ ] **Step 1: Run focused pytest commands for all touched backend behavior**
- [ ] **Step 2: Review changed files against `docs/coding_standards.json`**
- [ ] **Step 3: Summarize residual risk or skipped verification in `docs/exec_plans.md`**
- [ ] **Step 4: Run one final targeted regression command covering bootstrap, heartbeat, orchestrator, memory, and analyzer bridge**
