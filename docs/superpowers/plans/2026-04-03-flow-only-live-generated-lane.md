# Flow-Only Live Generated Lane Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Narrow the live generated-short video lane to Flow-only so a real `content_run` can reach a valid generated MP4 without deprecated provider fallbacks.

**Architecture:** Keep the existing `content_runs -> videogen worker -> scene chain` spine, but force candidate selection to Flow-backed accounts and replace the live runtime path with a dedicated `FlowAdapter` that wraps `scripts/flow_api_client.py`. Preserve the broader repo surface for now; this plan only changes the autopilot generated-video lane and its supporting account/runtime hooks.

**Tech Stack:** FastAPI, SQLAlchemy, Celery, pytest, Playwright CDP, OpenCV, `scripts/flow_api_client.py`

---

## Chunk 1: Flow-Only Routing Contract

### Task 1: Record the pivot

**Files:**
- Modify: `docs/exec_plans.md`

- [ ] **Step 1: Add the Flow-only pivot note to the active autopilot task**
- [ ] **Step 2: Run a quick doc sanity read**

Run: `Get-Content docs\exec_plans.md -TotalCount 220`
Expected: the active task notes the generated-video lane is being narrowed to Flow-only for live trials.

### Task 2: Lock failing routing tests

**Files:**
- Modify: `tests/core/videogen/test_router.py`

- [ ] **Step 1: Add a test that `provider_allowlist=["flow"]` filters out non-Flow accounts**
- [ ] **Step 2: Run the focused test to watch it fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\videogen\test_router.py -q`
Expected: FAIL because the router does not yet honor the allowlist.

- [ ] **Step 3: Implement the minimal router change**
- [ ] **Step 4: Re-run the focused router test**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\videogen\test_router.py -q`
Expected: PASS

## Chunk 2: Flow Runtime Adapter

### Task 3: Lock failing Flow adapter tests

**Files:**
- Create: `tests/core/videogen/adapters/test_flow_adapter.py`
- Modify: `tests/core/videogen/test_account_pool.py`

- [ ] **Step 1: Add a test that Flow accounts instantiate a dedicated adapter**
- [ ] **Step 2: Add tests that the adapter uses CDP/token + Flow client to generate and download a real file path**
- [ ] **Step 3: Run the focused tests to watch them fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\videogen\test_account_pool.py tests\core\videogen\adapters\test_flow_adapter.py -q`
Expected: FAIL because there is no Flow adapter/runtime yet.

- [ ] **Step 4: Implement `core/videogen/adapters/flow_adapter.py`**
- [ ] **Step 5: Wire `AccountPool` so provider `flow` uses the dedicated adapter**
- [ ] **Step 6: Re-run the focused Flow adapter tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\videogen\test_account_pool.py tests\core\videogen\adapters\test_flow_adapter.py -q`
Expected: PASS

## Chunk 3: Content-Run Generation Pivot

### Task 4: Lock failing generated-run tests

**Files:**
- Modify: `tests/core/workers/test_content_run_generation_worker.py`
- Modify: `tests/core/pipeline/test_planning_service.py`

- [ ] **Step 1: Add a test that the generated-short lane asks for Flow-only candidates**
- [ ] **Step 2: Add a test that fallback planning metadata prefers the Flow/Veo lane**
- [ ] **Step 3: Run the focused tests to watch them fail**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\workers\test_content_run_generation_worker.py tests\core\pipeline\test_planning_service.py -q`
Expected: FAIL because the worker/planner still use broader provider assumptions.

- [ ] **Step 4: Update worker/planner implementation with the smallest change that makes the tests pass**
- [ ] **Step 5: Re-run the focused generation/planning tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\workers\test_content_run_generation_worker.py tests\core\pipeline\test_planning_service.py -q`
Expected: PASS

## Chunk 4: Live-Lane Verification

### Task 5: Verify the touched backend lane

**Files:**
- Modify: `core/videogen/router.py`
- Modify: `core/videogen/account_pool.py`
- Create: `core/videogen/adapters/flow_adapter.py`
- Modify: `core/workers/videogen_worker.py`
- Modify: `core/pipeline/planning_service.py`
- Optionally create: `scripts/start_chrome_cdp_flow_dedicated.ps1`

- [ ] **Step 1: Run the focused backend regression suite**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\videogen\test_router.py tests\core\videogen\test_account_pool.py tests\core\videogen\adapters\test_flow_adapter.py tests\core\workers\test_content_run_generation_worker.py tests\core\pipeline\test_planning_service.py tests\core\videogen\test_scene_chain.py -q`
Expected: PASS

- [ ] **Step 2: If helper scripts or compose/env wiring changed, validate config**

Run: `docker compose config`
Expected: PASS

- [ ] **Step 3: Send the change set through reviewer and QA before presenting it as complete**
