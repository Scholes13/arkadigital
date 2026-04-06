# Arka Autopilot V1 Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver one trustworthy Arka autopilot lane that can create a generated short, review it with AI, and upload it to YouTube end-to-end without human intervention on the happy path.

**Architecture:** Add a dedicated `content_runs` control-plane model and a small `core/pipeline/` runtime layer that bridges the existing agent, videogen, editor, and publisher modules. Reuse current FastAPI, Celery, SceneChain, and YouTube publisher abstractions, but replace placeholder execution paths with real runtime services and stage transitions.

**Tech Stack:** Python 3.12+, FastAPI, SQLAlchemy async, Alembic, Celery, Redis, existing `Brain` and videogen modules, FFmpeg-based editing, YouTube Data API client libraries, pytest.

---

## File Structure

### Create

- `apps/api/src/models/content_run.py`
- `apps/api/src/schemas/content_run.py`
- `apps/api/src/routers/content_runs.py`
- `apps/api/src/services/content_runs.py`
- `apps/api/src/websocket/redis_bridge.py`
- `apps/api/alembic/versions/<timestamp>_add_content_runs_and_run_events.py`
- `core/pipeline/__init__.py`
- `core/pipeline/contracts.py`
- `core/pipeline/state_machine.py`
- `core/pipeline/run_manager.py`
- `core/pipeline/planning_service.py`
- `core/pipeline/review_service.py`
- `core/pipeline/edit_service.py`
- `core/pipeline/youtube_credentials.py`
- `shared/job_events.py`
- `tests/api/routers/test_content_runs.py`
- `tests/api/websocket/test_redis_bridge.py`
- `tests/api/migrations/test_content_runs_migration.py`
- `tests/api/services/test_content_runs.py`
- `tests/core/pipeline/test_state_machine.py`
- `tests/core/pipeline/test_planning_service.py`
- `tests/core/pipeline/test_review_service.py`
- `tests/core/pipeline/test_edit_service.py`
- `tests/core/pipeline/test_youtube_credentials.py`
- `tests/core/workers/test_celery_routes.py`
- `tests/integration/conftest.py`
- `tests/integration/test_autopilot_v1_pipeline.py`
- `tests/integration/test_autopilot_v1_failures.py`

### Modify

- `apps/api/pyproject.toml`
- `apps/api/src/main.py`
- `apps/api/src/models/account.py`
- `apps/api/src/models/__init__.py`
- `apps/api/src/models/niche.py`
- `apps/api/src/routers/__init__.py`
- `apps/api/src/routers/jobs.py`
- `core/agent/__init__.py`
- `core/agent/orchestrator.py`
- `core/publishers/youtube.py`
- `core/videogen/account_pool.py`
- `core/videogen/scene_chain.py`
- `core/workers/celery_app.py`
- `core/workers/videogen_worker.py`
- `core/workers/publish_worker.py`
- `core/workers/analytics_worker.py`
- `core/workers/scheduler.py`
- `tests/core/workers/test_workers.py`
- `tests/core/publishers/test_publishers.py`
- `tests/api/routers/test_jobs.py`
- `tests/integration/test_full_pipeline.py`
- `docs/exec_plans.md`

## Chunk 1: Runtime Recovery And Control Plane

### Task 1: Restore runtime-critical modules and dependency baseline

**Files:**
- Create: `apps/api/src/websocket/redis_bridge.py`
- Create: `shared/job_events.py`
- Modify: `apps/api/pyproject.toml`
- Modify: `apps/api/src/main.py`
- Modify: `core/agent/__init__.py`
- Test: `tests/api/routers/test_jobs.py`
- Test: `tests/api/websocket/test_redis_bridge.py`
- Test: `tests/core/workers/test_workers.py`

- [ ] **Step 1: Write the failing import/bootstrap tests**

```python
def test_app_imports_without_missing_runtime_modules():
    from apps.api.src.main import app
    assert app is not None
```

- [ ] **Step 2: Run the focused import tests and verify they fail with the current missing-module errors**

Run: `.\.venv\Scripts\python.exe -m pytest tests/api/routers/test_jobs.py -q`
Expected: import-time failure mentioning `redis_bridge` or related runtime module gaps.

- [ ] **Step 3: Add the required YouTube client libraries to `apps/api/pyproject.toml`**

```toml
"google-api-python-client>=2.170.0",
"google-auth>=2.41.0",
"google-auth-oauthlib>=1.2.0",
"google-auth-httplib2>=0.2.0",
```

- [ ] **Step 4: Create `shared/job_events.py` with a minimal typed event envelope and publish helper**

```python
@dataclass(slots=True)
class JobEvent:
    job_id: str
    stage: str
    status: str
    payload: dict[str, Any] = field(default_factory=dict)
```

- [ ] **Step 5: Create `apps/api/src/websocket/redis_bridge.py` with async publish/subscribe helpers that use `shared.job_events.JobEvent`**
- [ ] **Step 5.1: Add a failing websocket bridge test that proves a published job event reaches a connected websocket consumer**
- [ ] **Step 6: Update `apps/api/src/main.py` so websocket runtime setup imports the real bridge file**
- [ ] **Step 7: Inventory the ghost imports `external_fact_source` and `flow_short_runner`, then either restore minimal compatible modules or remove them from `core/agent/__init__.py` and other boot paths**
- [ ] **Step 7.1: If the source files cannot be recovered, implement minimal compatibility shims or remove the imports explicitly rather than leaving archaeological TODOs as blockers**
- [ ] **Step 8: Re-run the focused import tests and verify they pass**

Run: `.\.venv\Scripts\python.exe -m pytest tests/api/routers/test_jobs.py tests/api/websocket/test_redis_bridge.py tests/core/workers/test_workers.py -q`
Expected: focused suite passes import/collection.

- [ ] **Step 9: Commit**

```bash
git add apps/api/pyproject.toml apps/api/src/main.py apps/api/src/websocket/redis_bridge.py shared/job_events.py core/agent/__init__.py tests/api/routers/test_jobs.py tests/core/workers/test_workers.py
git commit -m "fix: restore runtime modules for autopilot bootstrap"
```

### Task 2: Add the `content_runs` control-plane model and state machine

**Files:**
- Create: `apps/api/src/models/content_run.py`
- Create: `apps/api/src/schemas/content_run.py`
- Create: `apps/api/src/services/content_runs.py`
- Create: `core/pipeline/contracts.py`
- Create: `core/pipeline/state_machine.py`
- Modify: `apps/api/src/models/account.py`
- Modify: `apps/api/src/models/__init__.py`
- Modify: `apps/api/src/models/niche.py`
- Create: `apps/api/alembic/versions/<timestamp>_add_content_runs_and_run_events.py`
- Test: `tests/core/pipeline/test_state_machine.py`
- Test: `tests/api/services/test_content_runs.py`
- Test: `tests/api/migrations/test_content_runs_migration.py`

- [ ] **Step 1: Write the failing state machine test**

```python
def test_can_transition_from_reviewing_to_needs_revision():
    from core.pipeline.state_machine import RunStatus, can_transition
    assert can_transition(RunStatus.REVIEWING, RunStatus.NEEDS_REVISION) is True
```

- [ ] **Step 2: Write the failing repository/service test for creating a content run with revision defaults**
- [ ] **Step 2.1: Add a failing transition-matrix test that proves invalid transitions such as `published -> generating` are rejected**
- [ ] **Step 3: Run the focused state and service tests and verify they fail because the model and services do not exist**

Run: `.\.venv\Scripts\python.exe -m pytest tests/core/pipeline/test_state_machine.py tests/api/services/test_content_runs.py -q`
Expected: missing model, missing schema, or invalid transition helper failures.

- [ ] **Step 4: Create `content_runs` SQLAlchemy model with explicit status, stage timestamps, prompt package JSON, review report JSON, publish result fields, nullable `account_id`, and FK relationships back to `Account` and `Niche`**
- [ ] **Step 5: Create Pydantic request/response schemas for content run create, list, retry, review report, and publish result views**
- [ ] **Step 6: Create `core/pipeline/contracts.py` Pydantic schemas for `PromptPackage`, `ReviewReport`, and `PublishSnapshot`**
- [ ] **Step 7: Implement `core/pipeline/state_machine.py` with allowed transitions and guard helpers**
- [ ] **Step 8: Implement `apps/api/src/services/content_runs.py` with `create_run`, `load_run`, `transition_run`, and `record_failure`**
- [ ] **Step 9: Add the Alembic migration for the new table and run it locally**
- [ ] **Step 9.1: Add a failing migration test that verifies `alembic downgrade -1` followed by `alembic upgrade head` is reversible for this migration**

Run: `cd apps/api; alembic revision --autogenerate -m "add content runs"; alembic upgrade head`

- [ ] **Step 10: Re-run the focused tests and verify they pass**
- [ ] **Step 11: Document any API contract changes caused by the new `content_runs`, `account_id`, or inverse ORM relationships in `docs/exec_plans.md`, and keep new response fields optional or defaulted where compatibility matters**
- [ ] **Step 12: Commit**

```bash
git add apps/api/src/models/content_run.py apps/api/src/schemas/content_run.py apps/api/src/services/content_runs.py core/pipeline/contracts.py core/pipeline/state_machine.py apps/api/src/models/__init__.py apps/api/alembic/versions tests/core/pipeline/test_state_machine.py tests/api/services/test_content_runs.py
git commit -m "feat: add content run control plane for autopilot v1"
```

## Chunk 2: API Entry And Planning Contract

### Task 3: Expose content-run API and enqueue the planning stage

**Files:**
- Create: `apps/api/src/routers/content_runs.py`
- Modify: `apps/api/src/routers/__init__.py`
- Modify: `apps/api/src/main.py`
- Modify: `apps/api/src/routers/jobs.py`
- Modify: `core/workers/celery_app.py`
- Test: `tests/api/routers/test_content_runs.py`
- Test: `tests/core/workers/test_celery_routes.py`

- [ ] **Step 1: Write the failing API test for creating a content run and enqueuing the planning task**

```python
@pytest.mark.asyncio
async def test_create_content_run_enqueues_planning(monkeypatch, client):
    queued = {}
    monkeypatch.setattr("apps.api.src.routers.content_runs.enqueue_plan_content_run", lambda run_id: queued.setdefault("run_id", run_id))
    response = await client.post("/api/v1/content-runs", json={"lane": "generated_short_youtube", "topic_input": "Roman empire fact short"})
    assert response.status_code == 201
    assert queued["run_id"]
```

- [ ] **Step 2: Add a failing Celery routing test that proves `plan_content_run` routes to `analytics`, `generate_content_run_video` to `videogen`, and `upload_content_run_to_youtube` to `publish`**
- [ ] **Step 3: Run the focused router and routing tests and verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/api/routers/test_content_runs.py tests/core/workers/test_celery_routes.py -q`
Expected: missing router or route map assertions fail.

- [ ] **Step 4: Implement `content_runs` router for create, get, list, and retry**
- [ ] **Step 5: Register the router in `apps/api/src/main.py`**
- [ ] **Step 6: Keep `jobs.py` as a compatibility surface, but add a deprecation-safe bridge that points generated-short use cases to `content_runs`**
- [ ] **Step 7: Extend `core/workers/celery_app.py` with explicit task names and routes so `plan` and `review` use `analytics`, `generate` and `edit` use `videogen`, and `upload` uses `publish`**
- [ ] **Step 8: Re-run the focused router and routing tests and verify they pass**
- [ ] **Step 9: Commit**

```bash
git add apps/api/src/routers/content_runs.py apps/api/src/routers/__init__.py apps/api/src/main.py apps/api/src/routers/jobs.py core/workers/celery_app.py tests/api/routers/test_content_runs.py
git commit -m "feat: expose content run api and queue planning stage"
```

### Task 4: Add the prompt-package planning service and orchestrator adapter

**Files:**
- Create: `core/pipeline/planning_service.py`
- Modify: `core/agent/orchestrator.py`
- Test: `tests/core/pipeline/test_planning_service.py`
- Test: `tests/core/agent/test_orchestrator.py`

- [ ] **Step 1: Write the failing planning-service test**

```python
@pytest.mark.asyncio
async def test_planning_service_returns_prompt_package(monkeypatch):
    ...
    package = await service.build_prompt_package(topic_input="Roman empire fact short")
    assert package.segment_prompts
    assert package.youtube_title
```

- [ ] **Step 2: Run the focused planning tests and verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/core/pipeline/test_planning_service.py tests/core/agent/test_orchestrator.py -q`
Expected: planner service or structured-output adapter does not exist yet.

- [ ] **Step 3: Implement `PlanningService` that uses the existing `Brain` or orchestrator adapter to build a serializable `PromptPackage`**
- [ ] **Step 4: Keep the planner output small and deterministic enough for retries**
- [ ] **Step 5: Add or update orchestrator helpers so the planner can ask for structured outputs without relying on the default no-op tool executor**
- [ ] **Step 6: Add a failing malformed-package test that proves invalid planner output is rejected before it enters the worker chain**
- [ ] **Step 7: Run the focused planning tests again and verify the malformed-package case also fails for the expected reason**
- [ ] **Step 8: Implement package validation and re-run the focused planning tests until they pass**
- [ ] **Step 9: Commit**

```bash
git add core/pipeline/planning_service.py core/agent/orchestrator.py tests/core/pipeline/test_planning_service.py tests/core/agent/test_orchestrator.py
git commit -m "feat: add prompt package planning service for autopilot runs"
```

## Chunk 3: Video Generation And Edit Pipeline

### Task 5: Wire encrypted video-gen accounts into the chosen generation lane

**Files:**
- Modify: `apps/api/src/models/videogen_account.py`
- Modify: `core/videogen/account_pool.py`
- Modify: `core/videogen/scene_chain.py`
- Modify: `core/workers/videogen_worker.py`
- Test: `tests/core/videogen/test_account_pool.py`
- Test: `tests/core/videogen/test_scene_chain.py`
- Test: `tests/core/workers/test_workers.py`

- [ ] **Step 1: Write the failing account-pool test proving DB-shaped rows with `credentials_encrypted` can be loaded after decryption**
- [ ] **Step 1.1: Add a failing account-pool test proving decrypted credentials are passed to the provider adapter and never leaked as ciphertext**
- [ ] **Step 2: Write the failing worker test proving the default videogen path no longer returns `/tmp/videogen/<job>.mp4`**
- [ ] **Step 2.1: Add a failing idempotency test proving a retried generation task skips duplicate generation when a final asset already exists**
- [ ] **Step 2.2: Add a failing provider-auth-error test proving invalid provider credentials surface a typed failure result**
- [ ] **Step 3: Run the focused videogen tests and verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/core/videogen/test_account_pool.py tests/core/videogen/test_scene_chain.py tests/core/workers/test_workers.py -q`
Expected: decryption, idempotency, or typed failure assertions fail.

- [ ] **Step 4: Add a runtime loader that converts `VideoGenAccount` DB rows into the shape expected by `AccountPool`**
- [ ] **Step 5: Standardize `AccountPool` to use decrypted credentials and avoid plaintext field assumptions**
- [ ] **Step 6: Keep `SceneChainPipeline` as the default V1 generation path and make its worker contract explicit**
- [ ] **Step 7: Register a real Celery generation task that delegates to the existing async worker helper, then update `execute_videogen_task()` so its default path resolves the real runtime generation service instead of placeholder output**
- [ ] **Step 8: Re-run the focused tests and verify they pass**
- [ ] **Step 9: Commit**

```bash
git add apps/api/src/models/videogen_account.py core/videogen/account_pool.py core/videogen/scene_chain.py core/workers/videogen_worker.py tests/core/videogen/test_account_pool.py tests/core/videogen/test_scene_chain.py tests/core/workers/test_workers.py
git commit -m "feat: wire encrypted videogen accounts into autopilot generation"
```

### Task 6: Add edit/composition and AI review services with bounded revision output

**Files:**
- Create: `core/pipeline/edit_service.py`
- Create: `core/pipeline/review_service.py`
- Modify: `core/workers/analytics_worker.py`
- Test: `tests/core/pipeline/test_edit_service.py`
- Test: `tests/core/pipeline/test_review_service.py`

- [ ] **Step 1: Write the failing edit-service test for converting generation output into a publishable vertical asset**
- [ ] **Step 1.1: Add a failing edit-service test that unpublishable output raises a typed exception instead of a generic error**
- [ ] **Step 2: Write the failing review-service test for `approve`, `revise_metadata`, and `regenerate_video` decisions**
- [ ] **Step 2.1: Add a failing review-service test proving revision requests beyond `max_revisions` fail terminally**
- [ ] **Step 3: Run the focused edit/review tests and verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/core/pipeline/test_edit_service.py tests/core/pipeline/test_review_service.py -q`
Expected: missing service or bounded-revision assertions fail.

- [ ] **Step 4: Implement `EditService` with deterministic output paths, thumbnail extraction, and publish-safe normalization**
- [ ] **Step 5: Implement `ReviewService` with a documented rubric constant and bounded revision-count handling**
- [ ] **Step 6: Update analytics or event wiring only as needed so review outcomes are persisted and observable**
- [ ] **Step 7: Re-run the focused tests and verify they pass**
- [ ] **Step 8: Commit**

```bash
git add core/pipeline/edit_service.py core/pipeline/review_service.py core/workers/analytics_worker.py tests/core/pipeline/test_edit_service.py tests/core/pipeline/test_review_service.py
git commit -m "feat: add edit and ai review services for autopilot runs"
```

## Chunk 4: Real YouTube Publish Path

### Task 7: Implement the real YouTube upload runtime and publish worker default path

**Files:**
- Create: `core/pipeline/youtube_credentials.py`
- Modify: `core/publishers/youtube.py`
- Modify: `core/workers/publish_worker.py`
- Test: `tests/core/pipeline/test_youtube_credentials.py`
- Test: `tests/core/publishers/test_publishers.py`
- Test: `tests/core/workers/test_workers.py`

- [ ] **Step 1: Write the failing credentials-loader test for building Google credentials from an encrypted `accounts` record with `platform=\"youtube\"`**
- [ ] **Step 1.1: Add a failing token-refresh test proving expired access tokens are refreshed and the upload is retried successfully**
- [ ] **Step 2: Write the failing publisher test that verifies the default upload path delegates to a real Google client wrapper instead of raising `NotImplementedError`**
- [ ] **Step 3: Write the failing publish-worker test proving the default worker path no longer returns synthetic post ids**
- [ ] **Step 3.1: Add a failing upload-retry-exhaustion test that proves terminal failure is recorded after bounded retry attempts**
- [ ] **Step 4: Run the focused YouTube tests and verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/core/pipeline/test_youtube_credentials.py tests/core/publishers/test_publishers.py tests/core/workers/test_workers.py -q`
Expected: missing refresh flow or default publisher implementation failures.

- [ ] **Step 5: Implement `youtube_credentials.py` to load and validate OAuth credentials from the existing `accounts` table, refresh tokens when possible, and persist refreshed encrypted payloads**
- [ ] **Step 6: Replace `_default_upload`, `_default_status`, `_default_delete`, and `_default_metrics` in `core/publishers/youtube.py` with real Google client-backed logic**
- [ ] **Step 7: Register a real Celery publish task that delegates to the existing async worker helper, then update `execute_publish_task()` so its default path resolves the YouTube publisher for V1 runs instead of returning a fake URL**
- [ ] **Step 8: Keep upload privacy default at `private` or `unlisted`, not `public`**
- [ ] **Step 9: Re-run the focused tests and verify they pass**
- [ ] **Step 10: Commit**

```bash
git add core/pipeline/youtube_credentials.py core/publishers/youtube.py core/workers/publish_worker.py tests/core/pipeline/test_youtube_credentials.py tests/core/publishers/test_publishers.py tests/core/workers/test_workers.py
git commit -m "feat: implement real youtube upload path for autopilot v1"
```

## Chunk 5: Stage Orchestration, Integration, And QA

### Task 8: Orchestrate the full worker chain and add integration coverage

**Files:**
- Create: `core/pipeline/run_manager.py`
- Modify: `core/workers/celery_app.py`
- Modify: `core/workers/scheduler.py`
- Create: `tests/integration/conftest.py`
- Modify: `tests/integration/test_full_pipeline.py`
- Create: `tests/integration/test_autopilot_v1_pipeline.py`
- Create: `tests/integration/test_autopilot_v1_failures.py`
- Modify: `docs/exec_plans.md`

- [ ] **Step 1: Write the failing integration test for `create content run -> plan -> generate -> edit -> review -> upload -> published`**

```python
@pytest.mark.asyncio
async def test_autopilot_v1_happy_path(...):
    ...
    assert final_run.status == "published"
    assert final_run.publish_video_id
```

- [ ] **Step 2: Add failing negative-path integration tests for revision exhaustion, provider credential failure, upload retry exhaustion, malformed prompt package recovery, and invalid state transition protection**
- [ ] **Step 3: Run the focused integration tests and verify they fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_autopilot_v1_pipeline.py tests/integration/test_autopilot_v1_failures.py -q`
Expected: happy path and failure-path suites both fail before orchestration exists.

- [ ] **Step 4: Implement `RunManager` to own stage transitions, task dispatch, metadata-only revision branching, and video-regeneration branching**
- [ ] **Step 5: Register stage tasks and task routing in `core/workers/celery_app.py`**
- [ ] **Step 6: Update `core/workers/scheduler.py` so scheduled automation targets registered stage tasks, not unregistered names**
- [ ] **Step 7: Keep the existing mocked `test_full_pipeline.py` but update it so its names and assertions reflect the new content-run lane**
- [ ] **Step 8: Re-run the focused integration suite and verify the happy path plus all failure-path cases pass**
- [ ] **Step 9: Run the broader backend verification set**

Run: `.\.venv\Scripts\python.exe -m pytest tests/api/routers/test_content_runs.py tests/api/services/test_content_runs.py tests/api/websocket/test_redis_bridge.py tests/core/pipeline/test_state_machine.py tests/core/pipeline/test_planning_service.py tests/core/pipeline/test_edit_service.py tests/core/pipeline/test_review_service.py tests/core/pipeline/test_youtube_credentials.py tests/core/publishers/test_publishers.py tests/core/workers/test_workers.py tests/core/workers/test_celery_routes.py tests/integration/test_autopilot_v1_pipeline.py tests/integration/test_autopilot_v1_failures.py -q`

- [ ] **Step 10: Record verification evidence and residual risks in `docs/exec_plans.md` using this fixed block**

```markdown
### Autopilot V1 Verification

- Commands run:
  - `...`
- Exit codes:
  - `0`
- Result counts:
  - passed: `...`
  - failed: `...`
  - skipped: `...`
- Skipped reasons:
  - `...`
- Smoke prerequisites:
  - `ARKA_SMOKE_PROVIDER`
  - `ARKA_SMOKE_VIDEOGEN_ACCOUNT_ID`
  - `ARKA_SMOKE_YOUTUBE_ACCOUNT_ID`
- Residual risks:
  - provider instability
  - YouTube API quota exhaustion
  - credential refresh edge cases
  - Celery worker crash mid-stage
  - Redis connection loss
```
- [ ] **Step 11: Commit**

```bash
git add core/pipeline/run_manager.py core/workers/celery_app.py core/workers/scheduler.py tests/integration/test_full_pipeline.py tests/integration/test_autopilot_v1_pipeline.py docs/exec_plans.md
git commit -m "feat: orchestrate autopilot v1 worker chain and verification"
```

### Task 9: Run environment-gated smoke QA for the real provider and YouTube upload

**Files:**
- Modify: `tests/integration/conftest.py`
- Modify: `docs/exec_plans.md`

- [ ] **Step 1: Add smoke fixtures and skip logic that require `ARKA_SMOKE_PROVIDER`, `ARKA_SMOKE_VIDEOGEN_ACCOUNT_ID`, and `ARKA_SMOKE_YOUTUBE_ACCOUNT_ID` to be set**
- [ ] **Step 1.1: Use explicit pytest smoke markers and skip logic such as `@pytest.mark.smoke` plus `@pytest.mark.skipif(...)` so CI can skip cleanly when credentials are absent**
- [ ] **Step 2: Document the smoke credential setup and skip behavior in `docs/exec_plans.md`**
- [ ] **Step 3: Prepare a dedicated smoke configuration with the chosen real videogen provider account and one private YouTube test channel**
- [ ] **Step 2: Run one real autopilot content run through the V1 lane**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_autopilot_v1_pipeline.py -q -m smoke`

- [ ] **Step 4: Verify the result includes a real final media asset and a real YouTube `video_id`**
- [ ] **Step 5: Document any skipped checks, credentials gaps, provider instability, quota limits, or manual follow-up in `docs/exec_plans.md`**
- [ ] **Step 6: Commit**

```bash
git add docs/exec_plans.md
git commit -m "docs: capture autopilot v1 smoke verification results"
```

---

## Review Gates

- After Chunk 1, request reviewer feedback on runtime repair and state-model boundaries.
- After Chunk 3, request reviewer feedback on generation/edit/review contracts.
- After Chunk 5 Task 8, request reviewer plus QA feedback on verification coverage before any merge decision.

## Notes For Execution

- Keep the V1 lane YouTube-only until Task 9 evidence exists.
- Do not broaden provider support during implementation unless a blocking runtime issue makes the chosen lane impossible.
- Preserve existing tests that validate generic publisher behavior, but tighten them around real runtime defaults for the V1 path.
- Update `docs/exec_plans.md` with exact pytest commands and real results instead of summary claims.
- Happy-path and failure-path integration suites must pass before merge consideration.
- Smoke tests may be skipped in CI when the documented credentials are absent, but any smoke failure with credentials present must be documented with provider, quota, and recovery notes before merge consideration.
