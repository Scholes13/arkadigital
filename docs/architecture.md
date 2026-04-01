# Architecture

## Purpose
This repository uses a Harness Engineering structure so product direction can stay human-led while implementation remains agent-friendly, reviewable, and consistent across patches.

## Product and Stack
- Product: Arka — AI-powered short-form video automation platform that discovers trending topics, generates videos (clipped and AI-generated), publishes to social media, tracks performance, and self-learns to improve content strategy.
- Backend: Python 3.12+, FastAPI (async, Uvicorn), SQLAlchemy (async ORM with asyncpg), Alembic migrations, Celery (4 worker queues), Pydantic
- AI layer: LiteLLM + 9Router (multi-provider LLM routing), ReAct agent orchestrator, three-tier memory system
- Video generation: 10 adapters (fal.ai, Sora, Flow, Hailuo, Runway, Veo, PiAPI, WaveSpeed, etc.), smart triple-layer routing (API → OAuth → Playwright)
- Video processing: yt-dlp, FFmpeg, Playwright
- Frontend: Next.js 14 App Router, React 18, TypeScript, Tailwind CSS, Radix UI, Recharts, SWR, Bun
- Data: PostgreSQL 16, Redis 7 (Celery broker, cache, pub/sub)
- Storage: MinIO (S3-compatible object storage)
- Deployment: Docker Compose, Nginx reverse proxy
- Testing: pytest (async), TypeScript compiler checks

## Team Structure
- `PM Agent`
  - reads requests,
  - records meaningful work in `docs/exec_plans.md`,
  - breaks work into owned lanes,
  - and does not finalize implementation until standards and verification pass.
- `@coder_backend`
  - owns FastAPI routes, Celery workers/tasks, SQLAlchemy models, Alembic migrations, core engines (clip, editor, composer), AI agent system (brain, orchestrator, memory), video generation adapters and router, publishers, analyzers, resilience modules, shared utilities, and backend tests.
- `@coder_frontend`
  - owns Next.js App Router pages, React components, hooks, client state, Tailwind styling, WebSocket consumers, and frontend tests.
- `@qa`
  - owns verification execution, smoke-test design, regression passes, reproducible bug notes, and validation evidence.
- `@reviewer`
  - validates work against `docs/coding_standards.json`,
  - checks architecture drift, security-sensitive changes, standards compliance, and contract mismatches.

## Harness Agent Mapping
- The harness exposes reusable sub-agent types, not permanent named teammates.
- Role names such as `@coder_backend`, `@coder_frontend`, and `@reviewer` are operating roles assigned by the `PM Agent`.
- 9Router combo selection is a separate routing concern from harness sub-agent type selection.
- Concrete mapping:
  - `@coder_backend` => `worker`
  - `@coder_frontend` => `worker`
  - `@qa` => `explorer` for read-only verification and evidence gathering
  - `@qa` => `worker` when the task is to add or update dedicated tests or smoke helpers
  - `@reviewer` => `explorer` for read-only review and standards validation
  - `@reviewer` => `default` when review requires broader reasoning or adjudication
  - repository discovery, tracing, and impact analysis => `explorer`
- Preferred 9Router combos:
  - implementation executors => `Coder`
  - debugger, long-reasoning, and review lanes => `Debugger`
  - repository discovery and read-only verification lanes => `Exploler`
- Sub-agents are spawned on demand, scoped to a task, and closed after the task is complete.

## Workflow
1. A product or maintenance request arrives.
2. `PM Agent` checks the current repo state and records meaningful work in `docs/exec_plans.md`.
3. `PM Agent` splits the work by ownership boundary.
4. `@coder_backend` and `@coder_frontend` implement only inside their assigned boundaries unless the plan explicitly coordinates a contract change.
5. `@qa` validates behavior, smoke paths, and regression coverage expectations.
6. `@reviewer` checks the result against `docs/coding_standards.json`.
7. Work is only presented as complete after required verification passes and remaining risk is stated clearly.

## Directory Boundaries

### Backend-owned areas
- `apps/api/` — FastAPI routers, models, schemas, websocket
- `core/agent/` — AI orchestrator, brain, memory, educational shorts agent
- `core/engines/` — Video processing (clip, edit, compose)
- `core/videogen/` — AI video generation (adapters, router, credits, account pool)
- `core/publishers/` — Multi-platform publishing (YouTube, TikTok, Instagram, Facebook)
- `core/analyzers/` — Trend analysis, performance tracking, self-learning
- `core/resilience/` — Circuit breakers, pipeline state
- `core/workers/` — Celery tasks and beat scheduler
- `shared/` — Config, DB session, Redis client, S3 storage, encryption
- `scripts/` — Operational and utility scripts
- `tests/` — pytest test suite

### Frontend-owned areas
- `apps/dashboard/src/app/` — Next.js App Router pages and layouts
- `apps/dashboard/src/components/` — React components
- `apps/dashboard/src/hooks/` — Custom hooks
- `apps/dashboard/src/lib/` — Client utilities
- `apps/dashboard/src/types/` — TypeScript types

### Shared coordination areas
- `docs/`
- `AGENTS.md`
- `README.md`
- API contracts between FastAPI backend and Next.js dashboard
- WebSocket event contracts (`/ws` endpoint and Redis pub/sub bridge)

## Repository-specific Rules
- Prefer repository-local architecture truth over conversational memory.
- Keep `AGENTS.md` short; move durable detail into `docs/`.
- Preserve the existing monorepo structure (`apps/`, `core/`, `shared/`).
- The AI agent system (`core/agent/`) is backend-owned but architecturally sensitive — changes require reviewer sign-off.
- Video generation adapters follow a common interface pattern; new adapters must conform to the existing adapter base class.
- Celery workers are organized into 4 queues (`clip`, `videogen`, `publish`, `analytics`); do not mix queue responsibilities.
- Do not add new dependencies or top-level directories without approval.
- Do not commit credentials, OAuth tokens, or storage state files.
- The `config/HEARTBEAT.md` file is read at runtime by `core/agent/heartbeat.py`; do not remove or restructure it without updating the agent.

## Boundaries and Handoffs
- Backend changes that alter API response shapes or WebSocket event contracts must be documented as contract changes in `docs/exec_plans.md`.
- Frontend changes should consume existing API endpoints rather than inventing alternate data sources.
- Reviewer should block completion if a task crosses boundaries without a coordinated plan.
- QA should call out missing reproduction steps, missing smoke coverage, or unclear verification evidence before completion.
- `PM Agent` should prefer exploration before coding when the task requires discovery, tracing, or architecture impact analysis.
- Parallel implementation lanes are appropriate only when file ownership is disjoint enough to avoid merge churn.

## Completion Criteria
Work is only complete when:
- it matches the current execution plan,
- standards review passes,
- required verification passes,
- any skipped verification is stated explicitly,
- and the change does not quietly erode auth, data, or deployment boundaries.
