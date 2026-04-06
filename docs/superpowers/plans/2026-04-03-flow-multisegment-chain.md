# Flow Multi-Segment Chain Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade the live `generated_short_youtube` lane so it generates multiple chained Flow segments and composes them into a real final short before review/upload.

**Architecture:** Keep the existing `content_runs -> planning -> videogen -> edit -> review -> upload` spine, but make generation consume every `PromptPackage.segment_prompts` entry and make the edit stage own final composition. Use Flow-only routing for live generation, `SceneChainPipeline` for sequential segment creation, `VideoComposer` and `VideoEditor` for deterministic composition, and OpenCV only for lightweight probe/crop assistance.

**Tech Stack:** FastAPI, SQLAlchemy, Celery, pytest, Flow adapter, FFmpeg, OpenCV

---

## Chunk 1: Lock Multi-Segment Generation Behavior

### Task 1: Make the generation worker prove it uses all planned segments

**Files:**
- Modify: `tests/core/workers/test_content_run_generation_worker.py`
- Modify: `tests/integration/test_autopilot_v1_pipeline.py`

- [ ] **Step 1: Add a failing unit test that seeds three `segment_prompts` and asserts the generation path receives all three prompts in order**

- [ ] **Step 2: Add a failing unit test that proves per-segment durations are passed through instead of flattened into one shared duration**

- [ ] **Step 3: Add a failing unit test that proves the live Flow lane enables stop-on-first-error when chaining**

- [ ] **Step 4: Add a failing integration test that asserts the generated artifact for a multi-segment plan is not treated as a single raw prompt-only output**

- [ ] **Step 5: Run the focused tests to confirm they fail for the right reason**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\workers\test_content_run_generation_worker.py tests\integration\test_autopilot_v1_pipeline.py -q`
Expected: FAIL because the worker still collapses the prompt package to `segment_prompts[0]`, flattens duration handling, and does not yet require fail-fast chain behavior.

- [ ] **Step 6: Extend `SceneChainPipeline` to accept per-segment durations and a stop-on-first-error mode**

- [ ] **Step 7: Implement the smallest worker change that passes all segment objects into `SceneChainPipeline.generate_chained(...)`**

- [ ] **Step 8: Re-run the focused tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\workers\test_content_run_generation_worker.py tests\integration\test_autopilot_v1_pipeline.py -q`
Expected: PASS

## Chunk 2: Persist Chain Outputs and Metadata

### Task 2: Persist segment outputs and a chain manifest

**Files:**
- Modify: `tests/core/workers/test_content_run_generation_worker.py`
- Modify: `core/workers/videogen_worker.py`
- Optionally modify: `shared/pipeline_assets.py`

- [ ] **Step 1: Add a failing test that expects generated segment assets to be persisted under the run generated directory and a machine-readable `chain_manifest.json` to be produced**

- [ ] **Step 2: Add a failing test that asserts the generation stage keeps `video_asset_uri` on generated-stage material and does not claim the final composed asset**

- [ ] **Step 3: Run the focused generation-worker test**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\workers\test_content_run_generation_worker.py -q`
Expected: FAIL because only one output path is currently persisted.

- [ ] **Step 4: Implement manifest persistence and segment output collection in the generation worker**

- [ ] **Step 5: Re-run the focused generation-worker test**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\workers\test_content_run_generation_worker.py -q`
Expected: PASS

## Chunk 3: Make Edit Service Compose a Final Video

### Task 3: Replace thumbnail-only edit behavior with real composition

**Files:**
- Modify: `tests/core/pipeline/test_edit_service.py`
- Modify: `tests/core/workers/test_content_run_edit_worker.py`
- Modify: `core/pipeline/edit_service.py`

- [ ] **Step 1: Add a failing unit test that gives `EditService` a `run_id` plus generated asset path and expects it to resolve `generated/chain_manifest.json`**

- [ ] **Step 2: Add a failing unit test that gives `EditService` multiple generated segment paths and expects one composed `final.mp4` plus a thumbnail**

- [ ] **Step 3: Add a failing worker test that expects the edit stage to replace the raw generated asset path with a composed final asset path**

- [ ] **Step 4: Run the focused edit tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\pipeline\test_edit_service.py tests\core\workers\test_content_run_edit_worker.py -q`
Expected: FAIL because the edit service only extracts a thumbnail from the incoming asset.

- [ ] **Step 5: Implement minimal composition support in `EditService` using `VideoComposer` and `VideoEditor`**

- [ ] **Step 6: Re-run the focused edit tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\pipeline\test_edit_service.py tests\core\workers\test_content_run_edit_worker.py -q`
Expected: PASS

## Chunk 4: Add OpenCV-Assisted Probe and Safe Fallback

### Task 4: Add lightweight probe metadata without making OpenCV a hard dependency for success

**Files:**
- Modify: `tests/core/pipeline/test_edit_service.py`
- Modify: `core/pipeline/edit_service.py`

- [ ] **Step 1: Add a failing test that expects the edit service to record probe metadata for multiple segments and still succeed when OpenCV probing fails**

- [ ] **Step 2: Run the focused edit-service test**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\pipeline\test_edit_service.py -q`
Expected: FAIL because no probe metadata or fallback behavior exists yet.

- [ ] **Step 3: Implement lightweight OpenCV probe helpers and FFmpeg-only fallback behavior**

- [ ] **Step 4: Re-run the focused edit-service test**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\pipeline\test_edit_service.py -q`
Expected: PASS

## Chunk 5: Make Review Consume the Composed Output

### Task 5: Ensure downstream stages read the final stitched asset

**Files:**
- Modify: `tests/core/workers/test_content_run_review_worker.py`
- Modify: `tests/integration/test_autopilot_v1_pipeline.py`
- Modify: `core/workers/videogen_worker.py`
- Optionally modify: `core/pipeline/review_service.py`

- [ ] **Step 1: Add a failing review-worker test that asserts review is called with the composed `final.mp4`, not the first generated segment**

- [ ] **Step 2: Add a failing integration assertion that the happy path carries the composed asset through review**

- [ ] **Step 3: Run the focused review and integration tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\workers\test_content_run_review_worker.py tests\integration\test_autopilot_v1_pipeline.py -q`
Expected: FAIL because the current lane still treats the generated asset too early as final.

- [ ] **Step 4: Implement the smallest downstream wiring changes needed to keep review pointed at the composed output**

- [ ] **Step 5: Re-run the focused review and integration tests**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\workers\test_content_run_review_worker.py tests\integration\test_autopilot_v1_pipeline.py -q`
Expected: PASS

## Chunk 6: Focused Verification and Live Safety Check

### Task 6: Verify the touched backend lane

**Files:**
- Modify: `core/workers/videogen_worker.py`
- Modify: `core/pipeline/edit_service.py`
- Modify: `core/videogen/scene_chain.py`
- Optionally modify: `core/engines/composer.py`
- Modify: `tests/core/workers/test_content_run_generation_worker.py`
- Modify: `tests/core/pipeline/test_edit_service.py`
- Modify: `tests/core/workers/test_content_run_edit_worker.py`
- Modify: `tests/core/workers/test_content_run_review_worker.py`
- Modify: `tests/integration/test_autopilot_v1_pipeline.py`

- [ ] **Step 1: Run the focused regression suite**

Run: `.\.venv\Scripts\python.exe -m pytest tests\core\workers\test_content_run_generation_worker.py tests\core\pipeline\test_edit_service.py tests\core\workers\test_content_run_edit_worker.py tests\core\workers\test_content_run_review_worker.py tests\core\videogen\test_scene_chain.py tests\integration\test_autopilot_v1_pipeline.py -q`
Expected: PASS

- [ ] **Step 2: Run the wider touched-backend regression suite**

Run: `.\.venv\Scripts\python.exe -m pytest tests\api\routers\test_content_runs.py tests\api\services\test_content_runs.py tests\core\pipeline\test_planning_service.py tests\core\pipeline\test_review_service.py tests\core\workers\test_celery_routes.py tests\core\workers\test_workers.py -q`
Expected: PASS

- [ ] **Step 3: If compose or service wiring changed, validate Docker config**

Run: `docker compose config`
Expected: PASS

- [ ] **Step 4: Record the work and verification updates in `docs/exec_plans.md`**

- [ ] **Step 5: Send the final code change through reviewer and QA before calling the lane complete**
