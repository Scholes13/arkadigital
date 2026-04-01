# Agent Table of Contents

Start here, then follow the referenced files instead of adding large monolithic instructions to this file.

## Core References
- Architecture and repository boundaries: `docs/architecture.md`
- Strict coding constraints and review gates: `docs/coding_standards.json`
- Active execution plans, delivery history, and known tech debt: `docs/exec_plans.md`

## Operating Model
- The main agent acts as `PM Agent` and orchestrates work.
- Keep this file small. Store durable detail in the referenced docs instead of expanding this file.
- Do not present multi-file or multi-layer work as complete until it has been checked against `docs/coding_standards.json`.
- Use `context7` MCP for up-to-date library and framework documentation when current package behavior matters.

## Harness Roles
- `@coder_backend`
  Owns FastAPI routes, Celery workers, SQLAlchemy models, Alembic migrations, core engines, AI agent system, video generation adapters, publishers, analyzers, shared utilities, and backend tests.
- `@coder_frontend`
  Owns Next.js App Router pages, React components, hooks, client state, Tailwind styling, WebSocket consumers, and frontend tests.
- `@qa`
  Owns verification execution, smoke-test passes, regression checks, and reproducible validation notes.
- `@reviewer`
  Owns architecture drift checks, security review, contract validation, and verification review.
- `@debugger`
  Owns systematic bug investigation, root cause analysis, and targeted fixes.

## Harness Mapping
- `@coder_backend` => spawn `coder-backend` subagent (9router/ag/claude-sonnet-4-6)
- `@coder_frontend` => spawn `coder-frontend` subagent (9router/ag/claude-sonnet-4-6)
- `@qa` => spawn `qa` subagent (9router/ag/gemini-3-flash)
- `@reviewer` => spawn `reviewer` subagent (9router/ag/claude-opus-4-6-thinking)
- `@debugger` => spawn `debugger` subagent (9router/ag/claude-opus-4-6-thinking)
- repository exploration, impact analysis, and tracing => spawn `explore` (9router/ag/gemini-3.1-pro-high)
- planning and analysis => switch to `plan` (9router/ag/gemini-3.1-pro-high)

## MCP Servers (Global)
- `context7` — up-to-date library/framework docs (available to all agents)
- `supabase` — database introspection
- `agno` — AI agent framework docs

## Agent Definitions
Custom agents are defined globally in `~/.config/opencode/agents/` and available across all workspaces.
