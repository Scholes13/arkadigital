# Agent System Runtime Closure Design

**Problem**

Arka already has solid agentic building blocks in `core/agent/`, but the runtime loop is still incomplete. The biggest gaps are:
- production heartbeat falls back to a success-shaped no-op,
- the general-purpose orchestrator is not wired to the production `Brain`,
- persistent memory is stored but not effectively recalled after restart,
- analyzer outputs do not flow back into shared memory,
- some autonomous paths silently degrade to static fallback behavior.

**Goal**

Close the runtime loop so Arka's autonomous backend behaves like one coherent system:
- bootstrap a production-ready agent system once,
- make workers and API startup reuse that bootstrap,
- run a real heartbeat path in production,
- wire `Brain` into `AgentOrchestrator` through a stable adapter,
- make shared memory useful across process restarts,
- bridge analyzer outputs back into memory,
- preserve current repo boundaries and avoid broad architecture churn.

**Recommended Approach**

Use a small bootstrap module inside `core/agent/` as the single runtime composition root. It should create and cache the shared production instances for:
- `Brain`,
- `MemoryManager`,
- `AgentOrchestrator`,
- `HeartbeatChecker`,
- analyzer helpers used by analytics and discovery flows.

This keeps the existing modules mostly intact while fixing the missing wiring between them.

**Runtime Design**

1. `core/agent/bootstrap.py`
   - Expose `bootstrap_agent_system()` and `get_agent_system()`.
   - Build one in-process container with the runtime pieces Arka already has.
   - Provide a small `llm_fn` adapter that translates orchestrator calls into `Brain.complete_multi_turn(...)`.
   - Document clearly that this is a process-local singleton, not a cross-process shared runtime.

2. FastAPI and Celery startup
   - FastAPI lifespan should bootstrap the agent system once at app start.
   - Celery worker init should bootstrap it once per worker process.
   - Analytics jobs should fetch the live agent system instead of falling back to no-op stubs.
   - If bootstrap fails, API startup should fail loudly and worker startup should log and fail rather than pretending the runtime is healthy.

3. Heartbeat
   - `analytics_worker.run_heartbeat()` should default to the real `HeartbeatChecker`.
   - The default production check should use `Brain` reasoning plus deterministic system context.
   - Failure to bootstrap or run the heartbeat should surface as a failed analytics task, not a fake success.

4. Memory and recall
   - `MemoryManager.search()` and `semantic_search()` should include persisted DB entries, not only the in-memory cache.
   - Task context assembly should be able to include selected persisted task history and learned niche data.
   - Conversation persistence can stay lightweight for now; the more urgent win is making persisted long-term memory actually recallable.
   - DB-backed search should stay bounded and scoped to agent-private plus shared keys; avoid unbounded broad scans.

5. Analyzer bridge
   - Convert playbook/performance outputs into shared memory entries using existing key conventions:
     - `niche:<id>:playbook`
     - `niche:<id>:top_hashtags`
     - `niche:<id>:best_times`
   - Keep this bridge explicit and backend-owned rather than hiding it inside unrelated analyzer classes.
   - Shared-memory writes should reuse the bootstrapped runtime memory instance via `get_agent_system().memory`.

6. Silent degradation
   - Keep fallback behavior where useful, but log it clearly and avoid swallowing every exception without trace.
   - The educational shorts path should preserve fallback packaging while recording why the brain path degraded.

**Non-Goals**

- Replacing the Sora autonomous path, which is already a focused live workflow.
- Introducing new dependencies or new top-level directories.
- Building a fully persistent vector database or semantic embedding service in this pass.
- Refactoring the whole repo into a new agent architecture.

**Testing Strategy**

- Add failing tests first for:
  - real heartbeat default wiring,
  - bootstrap-driven analytics worker behavior,
  - orchestrator-to-brain adapter behavior,
  - DB-backed memory recall/search,
  - analyzer-to-memory sync behavior,
  - educational agent degradation logging behavior where practical.
- Keep verification focused on touched backend behavior via `pytest`.

**Risks**

- The current worktree is already dirty, so edits must avoid clobbering user changes.
- Some runtime objects are process-local by design; bootstrap should not pretend to share state across processes.
- Over-eager context injection could bloat prompts, so memory additions must stay bounded.

**Success Criteria**

- A production analytics job with `analyze_type=heartbeat` executes the real heartbeat logic by default.
- FastAPI and Celery can both access a bootstrapped agent system safely.
- The orchestrator can use the production `Brain` without bespoke per-call glue in each caller.
- Persisted memory is recallable after restart through normal memory APIs.
- Analyzer output can populate shared memory that later task execution can consume.
