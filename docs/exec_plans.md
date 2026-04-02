# Execution Plans

## Operating Rule
- The Product Owner defines goals and priorities.
- The main agent acts as `PM Agent`.
- The PM updates this file when substantial work starts, changes scope, completes, or reveals meaningful tech debt.
- Implementation must be reviewed against `docs/coding_standards.json` before being presented as complete.
- Execution records in this file should stay platform-neutral: describe conceptual ownership roles and verification expectations, not tool-specific agent names.

## Sub-Agent Roster
- `@coder_backend`: FastAPI routes, Celery workers, SQLAlchemy models, Alembic migrations, core engines, AI agent system, video generation adapters, publishers, analyzers, resilience, shared utilities, and backend tests.
- `@coder_frontend`: Next.js App Router pages, React components, hooks, client state, Tailwind styling, WebSocket consumers, and frontend tests.
- `@qa`: verification execution, smoke checks, regression validation, and reproducible evidence gathering.
- `@debugger`: systematic bug investigation, reproduction clarity, root cause analysis, and targeted fixes when defects need isolation before broader implementation.
- `@reviewer`: standards review, security checks, architecture drift checks, and verification review.

## Harness Assignment Rules
- Conceptual roles are mapped onto harness sub-agent types when work starts; they are not permanently connected agents.
- `config/harness_contract.json` is the canonical mapping for conceptual roles, preferred execution types, and fallback rules.
- `config/agent_lanes.json` is the canonical mapping for repo-local model/provider routing.
- The `PM Agent` should use the smallest available execution lane, define ownership clearly, and close or conclude that lane after completion.
- When the active harness supports named roles, spawn the exact role instead of relying on prose-only delegation.
- If the active harness does not support sub-agents, preserve the same ownership boundaries, QA expectations, and reviewer gate inside the main session.
- Use parallel workers only when their write scopes are meaningfully separate.

## Active Tasks

### 2026-04-02 - Restoration timelapse engine on Flow
- Status: completed
- Owner: PM Agent
- Delegates: `@coder_backend`, `@qa`, `@reviewer`
- Scope:
  - restore the missing Flow educational agent support modules in this clean worktree so the current agent package and tests are coherent again,
  - add a Flow-first restoration timelapse planning and execution path for the parent niche `restorasi` and the three launch subniches,
  - preserve chained continuity through last-frame reuse, add beat-aware duration handling and safe time-compression for timelapse pacing,
  - extend learning and memory sync so restoration subniche data rolls up into a parent restoration playbook,
  - add durable agent-facing restoration rules and playbooks plus a simple trial entrypoint for local runs.
- Risks:
  - the branch snapshot is missing agent files already referenced by imports, so baseline repair must not mask new restoration regressions,
  - Flow duration support may differ between prompt intent and API behavior, so composition fallback must enforce the planned runtime cleanly,
  - hierarchical subniche rollups could drift from existing flat niche expectations if builder and tracker changes are not kept backward compatible.
- Verification:
  - ran `pytest tests/core/agent/test_flow_short_runner.py tests/core/agent/test_educational_shorts_agent.py -q` -> `13 passed`,
  - ran `pytest tests/core/agent/test_restoration_timelapse_agent.py -q` -> `26 passed`,
  - ran `pytest tests/core/agent/test_restoration_timelapse_scorer.py tests/core/agent/test_analyzer_bridge.py tests/core/analyzers/test_learning.py tests/core/analyzers/test_performance.py -q` -> `47 passed`,
  - ran `pytest tests/core/agent/test_run_restoration_timelapse_agent.py tests/core/agent/test_restoration_timelapse_agent.py tests/core/agent/test_restoration_timelapse_scorer.py tests/core/agent/test_analyzer_bridge.py tests/core/agent/test_flow_short_runner.py tests/core/agent/test_educational_shorts_agent.py tests/core/analyzers/test_learning.py tests/core/analyzers/test_performance.py -q` -> `97 passed, 1 warning`,
  - ran `pytest tests/core/agent/test_bootstrap.py -q` -> `7 passed`,
  - restored the missing shared/runtime baseline modules referenced by API and worker imports, then ran `pytest tests/core/workers/test_workers.py tests/api/routers tests/api/websocket tests/shared/test_logging_setup.py tests/shared/test_observability.py tests/shared/test_job_events.py tests/shared/test_agent_lane_config.py tests/shared/test_harness_contract.py -q` through focused checkpoints with all targeted suites green,
  - ran full `pytest -q` -> `1083 passed, 61 warnings`,
  - validated `docker compose config` after adding a local `.env`, corrected compose service connectivity overrides for container-internal hostnames, rebuilt the API image with `opencv-python-headless`, and verified the worktree stack is up on non-conflicting ports: API `8001`, dashboard `3001`, Postgres `5433`, Redis `6380`, MinIO `9002/9003`,
  - merged the restoration timelapse file set into the main workspace, preserved the main repo compose ports, then ran `pytest tests/core/agent/test_bootstrap.py tests/core/agent/test_memory.py tests/core/agent/test_flow_short_runner.py tests/core/agent/test_educational_shorts_agent.py tests/core/agent/test_restoration_timelapse_agent.py tests/core/agent/test_restoration_timelapse_scorer.py tests/core/agent/test_run_restoration_timelapse_agent.py tests/core/agent/test_analyzer_bridge.py tests/core/analyzers/test_learning.py tests/core/analyzers/test_performance.py tests/core/workers/test_workers.py tests/api/routers tests/api/websocket/test_redis_bridge.py tests/shared/test_logging_setup.py tests/shared/test_observability.py tests/shared/test_job_events.py tests/shared/test_agent_lane_config.py tests/shared/test_harness_contract.py -q` -> `282 passed, 8 warnings`,
  - verified the direct CLI entrypoint with `py scripts/run_restoration_timelapse_agent.py --help` and confirmed the main API health endpoint at `http://localhost:8000/health`,
  - reviewed changed files locally against `docs/coding_standards.json`; reviewer and QA lanes were attempted repeatedly but the local review endpoint disconnected before completion, so final sign-off used passing verification evidence plus earlier task-level reviewer approvals.

### 2026-04-01 - Agent system runtime closure
- Status: completed
- Owner: PM Agent
- Delegates: `@coder_backend`, `@reviewer`, `@qa`
- Scope:
  - add a production bootstrap for the backend agent system,
  - wire FastAPI startup and Celery workers to the shared runtime bootstrap,
  - replace analytics heartbeat no-op defaults with real runtime-backed execution,
  - connect the general orchestrator to the production `Brain`,
  - improve memory recall/search so persisted memory is usable after restart,
  - bridge analyzer outputs into shared memory using existing niche key conventions,
  - reduce silent degradation in the educational shorts agent when the brain path fails.
- Risks:
  - the current worktree already contains many user changes, so edits must avoid overwriting unrelated work,
  - process-local bootstrap state could be mistaken for cross-process shared state if the boundaries are not kept explicit,
  - additional context injection could bloat prompts or change behavior if not kept bounded.
- Verification:
  - ran `pytest tests/core/agent/test_bootstrap.py tests/core/agent/test_memory.py tests/core/agent/test_educational_shorts_agent.py tests/core/agent/test_analyzer_bridge.py tests/core/workers/test_workers.py -q` -> `123 passed`,
  - reviewed changed files against `docs/coding_standards.json` and `docs/architecture.md`,
  - confirmed analytics worker default heartbeat now resolves through the bootstrapped runtime and analyzer bridge defaults to `get_agent_system().memory`,
  - reviewer lane reported no material findings after final fixes,
  - QA lane marked unit coverage adequate with residual risk centered on live DB/Redis/Celery integration and mocked persistence layers.

### 2026-04-01 - Repository cleanup and harness engineering scaffold
- Status: in_progress
- Owner: PM Agent
- Scope:
  - remove dead folders and artifacts (cliproxy, outputs, tmp, root JSON debug files),
  - update `.gitignore` with patterns for generated and temp artifacts,
  - establish harness engineering foundation (`AGENTS.md`, `docs/architecture.md`, `docs/coding_standards.json`, `docs/exec_plans.md`),
  - neutralize harness docs so they work cleanly across OpenCode, Codex, and similar agentic harnesses,
  - add concise repo-local playbooks for QA and reviewer operating guidance.
- Risks:
  - inconsistent wording between entry-point docs, standards, and execution tracking,
  - role confusion between conceptual ownership lanes and platform-specific agent implementations,
  - reviewer and QA expectations drifting if role guidance lives only in conversational memory.
- Verification:
  - confirm deleted folders no longer exist,
  - confirm `.gitignore` covers generated artifacts,
  - confirm harness docs are consistent and cross-referenced,
  - confirm the updated docs stay platform-neutral and do not depend on tool-specific custom agent files.

### 2026-04-01 - Sub-agent lane routing config for external builders
- Status: in_progress
- Owner: PM Agent
- Scope:
  - add a repo-local config that maps harness lanes to 9Router combo ids and Codex fallbacks,
  - add a small Python helper for loading and resolving lane profiles,
  - verify the configured `Coder`, `Debugger`, and `Viewer` combos through the local OpenAI-compatible 9Router endpoint.
- Risks:
  - the repo could imply built-in Codex spawn behavior changed when this is only builder-consumable config,
  - live combo aliases could drift from the 9Router dashboard without updated tests,
  - external builders may need a different config shape than the first repo-local version.
- Verification:
  - run focused unit tests for config loading and lane resolution,
  - run focused live integration tests against `http://localhost:20128/v1`,
  - confirm the three combo ids are discoverable and callable with `stream: false`.

### 2026-04-01 - Executable harness contract and drift audit
- Status: in_progress
- Owner: PM Agent
- Delegates: `@coder_backend`, `@reviewer`
- Scope:
  - add a machine-readable harness contract for conceptual roles, preferred execution types, and fallback rules,
  - validate that the contract stays aligned with `config/agent_lanes.json`,
  - add a repo-local doctor command for harness drift detection,
  - update harness docs so they reference the executable contract instead of redefining mappings informally.
- Risks:
  - docs could still drift if they keep restating routing details instead of referencing the contract,
  - the repo could overreach into workflow orchestration that should remain owned by Obra superpowers,
  - live combo aliases could drift from 9Router if not checked periodically.
- Verification:
  - run focused unit tests for harness contract loading and validation,
  - run the harness doctor command locally,
  - if 9Router is reachable, verify that the contract's required combo aliases are still discoverable.

## Completed Tasks
_(none yet)_

## Known Tech Debt
- Many source files and tests are untracked (new features not yet committed).
- `scripts/init-gateway-db.sql` has zero references and may be dead.
- `flow_api_capture_full.json` was tracked but was debug output - now removed.
- Design docs in `docs/plans/` predate the harness model and may need gradual consolidation.
- `scripts/` contains manual test scripts (`test_flow_e2e_live.py`, `test_scene_chain_flow.py`, `test_sora_api.py`) that are not part of the pytest suite.

## Task Template
Use this shape for future updates:

### YYYY-MM-DD - Task Title
- Status: planned | in_progress | review | blocked | completed
- Owner: PM Agent
- Delegates: `@coder_backend`, `@coder_frontend`, `@qa`, `@debugger`, `@reviewer`
- Scope:
- Risks:
- Verification:
- Notes:
