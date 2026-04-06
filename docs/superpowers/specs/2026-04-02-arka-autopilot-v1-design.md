# Arka Autopilot V1 Design

## Goal

Build a narrow, production-oriented autopilot pipeline for Arka that can turn an AI-selected topic into a finished short-form video, review the output with an AI quality gate, and upload the approved result to YouTube without requiring a human operator during the happy path.

The first release should:

- focus on a single lane: `AI Agent -> Prompt Package -> Video Generation -> Edit/Compose -> AI Revision Gate -> YouTube Upload`
- use YouTube as the only publishing target
- prefer one video generation path that is already closest to reality in the repo instead of supporting every provider at once
- keep the agent as planner and evaluator, with all side effects routed through explicit runtime services and workers
- produce a machine-trackable lifecycle for every run so the dashboard and workers can agree on status

## Product Boundary

This release should not attempt to solve the original full-platform vision in one pass. The repo already contains broad ambitions for multi-platform publishing, discovery, clip extraction, and multiple video providers, but the current worktree audit shows the critical gap is execution wiring, not missing feature breadth.

Autopilot V1 should therefore optimize for one complete loop rather than many partial ones:

- one runtime lane
- one state machine
- one upload target
- one bounded revision loop
- one verifiable end-to-end smoke path

Anything outside this lane should be treated as out of scope unless it directly supports the loop.

## Operating Assumptions

The design is based on the current repository state:

- `apps/api/src/routers/jobs.py` currently manages jobs as CRUD records, not execution triggers
- `core/agent/orchestrator.py` can reason about tool plans, but its default executor is still non-operational
- `core/workers/videogen_worker.py` and `core/workers/publish_worker.py` still fall back to placeholder behavior when not explicitly injected
- `core/publishers/youtube.py` is architecturally present but not yet implemented for real uploads
- `core/videogen/scene_chain.py` and related generation components are the best existing base for a generated-video lane
- `apps/api/src/main.py` imports `apps.api.src.websocket.redis_bridge` at module load time, and that file is currently missing
- compiled-but-missing modules such as `core.agent.external_fact_source` and `core.agent.flow_short_runner` indicate the current runtime surface is partially broken

The design should extend these pieces instead of adding a parallel architecture.

## User Outcome

For Autopilot V1, the success case should look like this:

1. Scheduler or API creates a content run for a niche/topic.
2. The agent produces a prompt package and generation plan.
3. A video worker renders one short video through the selected generation lane.
4. An edit/composition worker normalizes the asset into a publishable vertical short.
5. An AI quality gate evaluates the result.
6. If quality is below threshold, the system performs a bounded self-revision loop.
7. If quality is acceptable, the system uploads to YouTube as `private` or `unlisted`.
8. The system stores publish metadata and moves the run to a terminal state.

This must be observable from the database and API, not inferred from logs.

## Scope Decision

### In scope

- runtime boot closure for the autopilot path
- content run state machine for generated shorts
- execution wiring from API or scheduler into Celery workers
- one video generation lane
- one editing/composition lane
- one AI review and revision gate
- one real YouTube upload implementation
- one end-to-end smoke test and one mocked regression suite

### Out of scope for V1

- TikTok, Instagram, Facebook publishing
- clip-from-YouTube ingestion lane
- multi-provider routing across every supported video model
- manual dashboard review workflow
- public-first publishing by default
- analytics-based prompt learning beyond capturing data needed for later phases

## Architecture Direction

The runtime should be split into five responsibilities with explicit boundaries.

### 1. Control Plane

The control plane owns durable state and job orchestration metadata. It should be the single source of truth for what a run is doing right now.

This can be implemented by extending the existing job model or by introducing a dedicated `content_runs` table. The preferred direction is to introduce a dedicated run model, because the current `jobs` table is too generic and the target workflow needs richer stage-specific metadata.

Each run should store:

- niche or content lane
- topic input
- current stage
- revision count
- prompt package snapshot
- generated asset references
- upload intent and publish result
- failure reason and retryability

### 2. Agent Planning Layer

The agent should decide what to generate and how to revise, but it should not directly perform side effects. The orchestrator should emit a structured package such as:

- `creative_brief`
- `scene_or_segment_plan`
- `generation_constraints`
- `edit_instructions`
- `publish_metadata`
- `review_focus_points`

That package becomes the contract between planning and execution.

### 3. Execution Layer

All heavy or stateful work should happen inside workers and runtime services:

- planning worker
- video generation worker
- editing worker
- review worker
- upload worker

The execution layer should be invoked by queue messages, not by synchronous API chaining.

### 4. Quality Gate

The quality gate should be a first-class stage rather than a boolean afterthought. It should decide:

- `approve_for_upload`
- `revise_prompt_package`
- `revise_publish_metadata`
- `fail_terminal`

The revision loop must be bounded. A run should not endlessly regenerate.

### 5. Publisher Layer

The YouTube publisher should be the only production publisher in V1. It should upload, return a real `video_id`, persist the result, and expose lightweight status retrieval.

## Primary Data Flow

```mermaid
flowchart LR
    A["Scheduler or API trigger"] --> B["Create content run"]
    B --> C["Agent planner builds prompt package"]
    C --> D["Queue video generation task"]
    D --> E["Render video segments / final asset"]
    E --> F["Edit and compose publishable short"]
    F --> G["AI quality gate"]
    G -->|approved| H["Queue YouTube upload"]
    G -->|revise video| I["Revision planner"]
    I --> D
    G -->|revise metadata only| M["Refresh title / description / tags"]
    M --> H
    H --> J["Persist publish result"]
    J --> K["Terminal state and analytics seed"]
```

## Data Model Decision

Autopilot V1 needs a more expressive lifecycle than the current `pending | processing | completed | failed` job status model.

The preferred design is a dedicated `content_runs` table plus stage-specific event records. If the team needs to minimize schema work, the fallback is to extend `jobs` with a richer enum and typed metadata, but that is second-best because it mixes old and new responsibilities.

The model should live in `apps/api/src/models/content_run.py`, be migrated with Alembic in the existing `apps/api/alembic/versions/` tree, reference `niches.id` through a nullable foreign key, and also allow a stable `niche_key` string for agent-facing prompt context. It should also allow a nullable `account_id` foreign key to `accounts.id` so the upload stage can resolve a specific YouTube publishing account without relying on implicit selection rules. Asset locations should use the same storage URI conventions already used elsewhere in the repo for MinIO or S3-compatible paths. The inverse ORM relationships should be added on `Niche` and `Account` when the model is introduced.

### Recommended `content_runs` fields

- `id`
- `lane` such as `generated_short_youtube`
- `niche_id` or `niche_key`
- `account_id`
- `topic_input`
- `status`
- `current_stage`
- `prompt_package_json`
- `revision_count`
- `max_revisions`
- `video_asset_uri`
- `thumbnail_asset_uri`
- `transcript_text`
- `review_report_json`
- `publish_target`
- `publish_status`
- `publish_video_id`
- `publish_url`
- `error_code`
- `error_message`
- `created_at`
- `updated_at`

For this lane, `content_runs` should become the primary execution record, while the existing `jobs` table remains a compatibility layer for older flows. Generated-short YouTube automation should not create parallel authoritative records in both tables without a clear ownership rule.

### Required status vocabulary

- `planned`
- `planning`
- `queued_for_generation`
- `generating`
- `queued_for_edit`
- `editing`
- `queued_for_review`
- `reviewing`
- `needs_revision`
- `queued_for_upload`
- `uploading`
- `published`
- `failed`
- `abandoned`

The dashboard can still map these into friendlier labels, but the backend needs the explicit state machine.

## Runtime Contracts

The V1 lane should define typed contracts between stages.

### Prompt Package

The planner output should be serializable and stable enough to be retried. It should be defined as a Pydantic schema in the API/backend layer and include:

- title or working title
- short hook
- visual concept
- segment prompts
- provider preferences
- duration target
- subtitle or caption intent
- YouTube title, description, and tags draft
- review rubric hints

### Review Report

The review stage should output a named Pydantic schema with:

- numeric or categorical quality score
- major failure reasons
- revision recommendation
- prompt changes if regeneration is recommended
- metadata changes if only upload packaging needs adjustment

### Publish Result

The upload stage should output a named Pydantic schema with:

- `video_id`
- canonical YouTube URL
- privacy status used for upload
- uploaded title and description snapshot
- upload timestamp

## AI Revision Policy

The revision loop should be cheap, bounded, and explicit.

### Revision rules

- default maximum revisions: `2`
- revision should prefer the cheapest corrective step first
- metadata-only issues should not trigger video regeneration
- prompt-only issues should rebuild the prompt package before regeneration
- unrecoverable provider or policy issues should fail terminally with a clear reason

`max_revisions` should remain configurable per run, but the API and service layer should default it to `2` unless a caller explicitly overrides it.

### Examples

- weak title/caption but acceptable video: revise metadata only
- broken continuity or unreadable visuals: regenerate video
- unsafe or policy-risk output: fail and surface the reason

## Video Generation Strategy

The repo currently has multiple video-generation concepts, but V1 should commit to one lane that can actually be wired end-to-end.

The recommended base is:

- `SceneChainPipeline` for structured segment generation
- existing account pool and router concepts, after fixing the DB credential wiring
- one provider path chosen by current viability in the repo and environment

The system should avoid “universal provider support” in the first pass. Instead, it should expose one provider adapter contract that the worker can call consistently, then optionally widen later.

## Editing Strategy

The editing stage should take generation output and make it upload-safe rather than trying to artistically rescue any possible bad render.

The editing stage should be implemented as a new Celery task in `core/workers/` that delegates to the existing editing engines in `core/engines/editor.py` and `core/engines/composer.py`. It should not introduce a second editing engine hierarchy.

### Editing responsibilities

- normalize to vertical publish dimensions
- trim or compose to target duration bucket
- add subtitles if available from generated transcript or caption plan
- normalize loudness when audio exists
- extract thumbnail frame
- write deterministic output paths and storage references

The editing layer should reject outputs that cannot be made publish-safe instead of silently pushing poor artifacts downstream.

## YouTube Upload Strategy

V1 should use the official YouTube Data API path, not browser automation, as the primary publisher.

### Upload policy

- initial privacy status should default to `private` or `unlisted`
- upload should return the real `video_id`
- retry should be limited and idempotent
- publish metadata should be persisted exactly as sent

### Required libraries

- `google-api-python-client`
- `google-auth`
- `google-auth-oauthlib`
- `google-auth-httplib2`

### Optional but recommended libraries

- `tenacity` only if the existing resilience helpers are insufficient for a specific Google API retry edge case
- `opencv-python-headless` only if frame scoring moves beyond FFmpeg-based extraction

Retry and failure isolation should prefer the existing resilience layer in the repo, including `core.resilience.circuit_breaker`, before introducing a second retry abstraction.

## YouTube OAuth Credential Model

V1 should store YouTube publishing credentials in the existing `accounts` table, not in `videogen_accounts`.

### Account shape

- `accounts.platform = "youtube"`
- `accounts.credentials_encrypted` stores the encrypted OAuth token bundle
- `accounts.username` stores the human-readable channel or operator identity

### Token contents

The encrypted credential payload should include:

- client id
- client secret
- refresh token
- access token if available
- token expiry timestamp if available
- channel metadata needed at upload time

### Refresh policy

- upload and status calls should load decrypted credentials at runtime
- if the access token is expired and a refresh token exists, refresh before making the API call
- if token refresh fails, move the run to a terminal failure with a credential-specific error code
- credential refresh should update the encrypted stored payload so the next task uses the new token state

## API Surface

The API should expose a narrow control surface for V1.

### Required endpoints

- create a content run
- get content run by id
- list content runs with status filters
- request retry for a failed or review-blocked run
- view review report and publish result

The API does not need a rich manual editing workflow for V1.

## Worker Wiring

The current repo already uses Celery, so the V1 design should reuse it but with explicit stage tasks.

### Required task chain

- `plan_content_run`
- `generate_content_run_video`
- `edit_content_run_video`
- `review_content_run_video`
- `upload_content_run_to_youtube`

These must be implemented as real Celery tasks registered on the Celery app, not only as standalone async helper functions. The current repo's worker helpers are not sufficient on their own for queue-driven execution.

### Queue routing decision

To keep V1 narrow and avoid a queue explosion:

- `plan_content_run` uses the existing `analytics` queue
- `generate_content_run_video` uses the existing `videogen` queue
- `edit_content_run_video` uses the existing `videogen` queue
- `review_content_run_video` uses the existing `analytics` queue
- `upload_content_run_to_youtube` uses the existing `publish` queue

This keeps the infrastructure footprint small while still separating heavy media work from planning and publishing.

Each task should:

- load the run
- verify the run is in an expected state
- update state before side effects
- persist outputs
- enqueue the next task or terminal transition

This avoids the current “logic exists but nothing triggers it” problem.

### Quality gate implementation anchor

The quality gate should use the existing `Brain` / LLM infrastructure through a dedicated review service and review prompt template. It should not be a free-floating ad hoc LLM call hidden inside a worker.

### Idempotency rule

Each task must follow a state-check-before-act pattern:

- load the run
- verify the run is still in the expected pre-action status
- skip duplicate work if the next-stage artifact already exists
- avoid re-upload when `publish_video_id` is already populated

This is the minimum deduplication strategy required for Celery retries.

## Observability

The autopilot path must be inspectable without reading console logs.

### Required observability outputs

- state transitions stored in DB
- stage timestamps
- structured error code and message
- websocket or event publication for dashboard progress
- minimal metrics for durations, retries, and publish success

The missing runtime files such as `redis_bridge` and `job_events` should be restored or replaced as part of this work. `redis_bridge` is boot-critical because the API currently imports it at startup, while `job_events` is required for reliable progress propagation and dashboard updates. The missing ghost modules `external_fact_source` and `flow_short_runner` should also be explicitly inventoried and either restored or removed from the runtime surface during the first implementation step.

## Security And Credential Handling

Credential handling should be unified around encrypted-at-rest storage and runtime decryption only when a worker needs the secret.

This is especially important because the current repo already stores `credentials_encrypted` for video-gen accounts while some runtime code still expects plaintext `credentials`.

The V1 lane should standardize:

- encrypted credentials in DB
- runtime decrypt helper
- typed service loaders for provider accounts and YouTube credentials

No worker should assume plaintext DB fields.

## Dependency Direction

The design should preserve these boundaries:

- API routers call services, not low-level engines directly
- workers call runtime services and engines, not routers
- agent planner emits packages, not shell commands or direct upload logic
- publisher implementation is isolated from planning

This reduces future drift and makes the lane easier to test.

## Verification Strategy

V1 is only complete when all three verification layers exist.

### 1. Focused unit and service tests

- state machine tests
- planner contract tests
- credential loading tests
- YouTube publisher tests with mocked Google client
- worker transition tests

### 2. Mocked integration path

One regression test should verify:

- create run
- queue planning
- simulate generation/edit/review/upload services
- final state becomes `published`

### 3. Real smoke path

One environment-gated smoke path should verify:

- a real provider can generate the selected test clip
- a real edit step produces final media
- a real YouTube upload returns a `video_id`

This path can target a dedicated private test channel.

## Implementation Order

The work should happen in this order:

1. restore or replace missing runtime modules that currently break startup, especially `apps/api/src/websocket/redis_bridge.py`, `shared/job_events.py`, and the ghost imports under `core/agent/`
2. add the content-run state model and service layer
3. wire API and Celery task progression
4. connect encrypted account loading to the chosen video generation lane
5. replace placeholder generation and publish worker behavior
6. implement the AI review and bounded revision loop
7. implement the real YouTube upload path
8. add mocked integration coverage and environment-gated smoke verification

## Libraries

### Required additions

- `google-api-python-client`
- `google-auth`
- `google-auth-oauthlib`
- `google-auth-httplib2`

### Optional additions

- `tenacity`
- `opencv-python-headless`

No broader library expansion should happen in V1 unless execution uncovers a concrete gap.

## External Reference Patterns

These references should inform direction, not be copied literally.

- [ShortGPT](https://github.com/RayVentura/ShortGPT): useful as a reference for structured content automation and editing abstractions
- [YASGU](https://github.com/hankerspace/YASGU): useful as a narrow “generate and upload to YouTube” reference
- [Gemini YouTube Automation](https://github.com/ChaituRajSagar/gemini-youtube-automation): useful for a simple generator/uploader split
- [n8n Veo3 + YouTube + Google Suite workflow](https://n8n.io/workflows/6374-automate-ai-video-production-and-distribution-with-veo3-youtube-and-google-suite/): useful for control-plane and polling concepts
- [n8n Veo3 + Gemini + YouTube Shorts workflow](https://n8n.io/workflows/8004-generate-and-publish-ai-cinematic-videos-to-youtube-shorts-using-veo3-and-gemini/): useful for a narrow scheduled short-video automation loop

The consistent lesson across these examples is that successful systems start narrow and operational, then widen later.

## Risks

### Risk: bootstrap work balloons into a repo-wide repair

Mitigation:

- constrain V1 to the generated-short lane
- restore only modules required by this lane
- defer unrelated platform work

### Risk: video generation remains provider-fragile

Mitigation:

- standardize one provider contract first
- keep account loading explicit and testable
- fail fast on missing runtime credentials

### Risk: AI review becomes vague and inconsistent

Mitigation:

- use a small rubric with explicit reject reasons
- bound revision count
- persist review report for auditability

### Risk: upload works but is not trustworthy

Mitigation:

- use official YouTube API
- default to `private` or `unlisted`
- persist the exact upload response

## Success Criteria

The design is successful when:

- the backend can boot without missing-import failures on the autopilot path
- one API call or scheduler event can create a content run and move it through all stages
- workers no longer rely on placeholder generate/upload defaults for the V1 lane
- the system can self-revise within bounded limits
- a successful run produces a real YouTube `video_id`
- the dashboard or API can explain the current stage and failure reason of every run

## Non-Goals

V1 should not be judged on:

- multi-platform publishing breadth
- broad dashboard polish
- trend-discovery sophistication
- support for every video provider already mentioned in old design docs

The release is about finishing one trustworthy autopilot lane end-to-end.
