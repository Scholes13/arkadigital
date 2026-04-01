# Execution Plans

## Operating Rule
- The Product Owner defines goals and priorities.
- The main agent acts as `PM Agent`.
- The PM updates this file when substantial work starts, changes scope, completes, or reveals meaningful tech debt.
- Implementation must be reviewed against `docs/coding_standards.json` before being presented as complete.

## Sub-Agent Roster
- `@coder_backend`: FastAPI routes, Celery workers, SQLAlchemy models, Alembic migrations, core engines, AI agent system, video generation adapters, publishers, analyzers, resilience, shared utilities, and backend tests.
- `@coder_frontend`: Next.js App Router pages, React components, hooks, client state, Tailwind styling, WebSocket consumers, and frontend tests.
- `@qa`: verification execution, smoke checks, regression validation, and reproducible evidence gathering.
- `@reviewer`: standards review, security checks, architecture drift checks, and verification review.

## Harness Assignment Rules
- Conceptual roles are mapped onto harness sub-agent types when work starts; they are not permanently connected agents.
- 9Router combo choice is tracked separately from harness sub-agent type so routing can change without changing role ownership.
- Default mapping:
  - `@coder_backend` => `worker`
  - `@coder_frontend` => `worker`
  - `@qa` => `explorer`
  - escalated `@qa` for test-helper implementation => `worker`
  - `@reviewer` => `explorer`
  - escalated `@reviewer` => `default`
  - repository discovery or impact analysis => `explorer`
- Preferred 9Router combos:
  - implementation executors => `Coder`
  - debugger, long-reasoning, and review lanes => `Debugger`
  - repository discovery and read-only verification lanes => `Exploler`
- The `PM Agent` should spawn agents per task, define ownership clearly, and close them after completion.
- Use parallel workers only when their write scopes are meaningfully separate.

## Active Tasks

### 2026-04-01 - Repository cleanup and harness engineering scaffold
- Status: in_progress
- Owner: PM Agent
- Scope:
  - remove dead folders and artifacts (cliproxy, outputs, tmp, root JSON debug files),
  - update `.gitignore` with patterns for generated and temp artifacts,
  - establish harness engineering foundation (`AGENTS.md`, `docs/architecture.md`, `docs/coding_standards.json`, `docs/exec_plans.md`).
- Verification:
  - confirm deleted folders no longer exist,
  - confirm `.gitignore` covers generated artifacts,
  - confirm harness docs are consistent and cross-referenced.

## Completed Tasks
_(none yet)_

## Known Tech Debt
- Many source files and tests are untracked (new features not yet committed).
- `scripts/init-gateway-db.sql` has zero references and may be dead.
- `flow_api_capture_full.json` was tracked but was debug output — now removed.
- Design docs in `docs/plans/` predate the harness model and may need gradual consolidation.
- `scripts/` contains manual test scripts (`test_flow_e2e_live.py`, `test_scene_chain_flow.py`, `test_sora_api.py`) that are not part of the pytest suite.

## Task Template
Use this shape for future updates:

### YYYY-MM-DD - Task Title
- Status: planned | in_progress | review | blocked | completed
- Owner: PM Agent
- Delegates: `@coder_backend`, `@coder_frontend`, `@qa`, `@reviewer`
- Scope:
- Risks:
- Verification:
- Notes:
