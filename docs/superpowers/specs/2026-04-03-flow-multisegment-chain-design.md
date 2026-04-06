# Flow Multi-Segment Chain Design

## Goal

Upgrade the live `generated_short_youtube` lane from a single-segment proof-of-life into a real short-form pipeline that:

1. uses the full planned script structure,
2. generates multiple chained Flow segments,
3. composes them into one final vertical video,
4. applies lightweight OpenCV- and FFmpeg-backed preparation before review/upload,
5. keeps the current Flow-only live-trial scope.

The immediate success condition is narrower than "full production autopilot":

- a live `content_run` can consume multiple `segment_prompts`,
- generate more than one Flow clip in sequence,
- stitch those clips into one `final.mp4`,
- emit a usable thumbnail,
- and hand the composed result to the existing review/upload stages.

## Problem Statement

The current live lane proves that Flow generation works, but it is still structurally incomplete for short-form automation:

- planning already produces multiple `segment_prompts`,
- `SceneChainPipeline` already supports chained generation,
- but the worker only uses `segment_prompts[0]`,
- and the edit stage currently treats the first generated file as the final publish asset.

This creates a misleading result: the run reaches "video exists", but not "script-aware multi-shot short is ready".

## Scope

### In scope

- `generated_short_youtube` live lane only
- Flow-backed generation only
- multi-segment generation from `PromptPackage.segment_prompts`
- composition into a single final asset
- vertical normalization and lightweight OpenCV-assisted edit preparation
- persistence of generated segment files and final composed output
- worker and test updates needed to support the new lane behavior

### Out of scope

- non-Flow provider parity
- transcript generation
- heavy cinematic editing logic
- human review UX changes
- dashboard redesign
- multi-platform publishing changes

## Design Summary

The lane should become:

`planning -> multi-segment Flow chain -> generated segment persistence -> composition/edit preparation -> review -> upload`

The key change is to treat `PromptPackage.segment_prompts` as the runtime source of truth, instead of collapsing the lane to a single generated prompt.

## Proposed Approaches

### Approach A: Minimal proper chain

- Generate every planned segment through `SceneChainPipeline`.
- Persist each generated segment.
- Compose the final output with the existing `VideoComposer`.
- Use OpenCV only for thumbnail extraction and quality probes.

Pros:

- smallest safe upgrade,
- aligns well with current code,
- fastest route to a credible end-to-end short.

Cons:

- edit intelligence stays modest,
- no advanced reframing yet.

### Approach B: Full smart editor

- Generate multiple segments.
- Add OpenCV-driven subject/face-aware crop decisions and richer post-processing before composition.

Pros:

- stronger visual quality ceiling.

Cons:

- broader scope,
- more runtime complexity,
- higher risk of delaying live reliability.

### Approach C: Hybrid staged upgrade

- Implement Approach A first.
- Add bounded OpenCV enhancement hooks inside the edit stage so smarter post-processing can be layered in without redesigning the lane again.

Pros:

- reaches live value quickly,
- preserves a clear expansion path,
- best fit for the current worktree.

Cons:

- first pass still uses lightweight edit logic.

### Recommendation

Choose Approach C.

It keeps the implementation honest: first make the lane truly multi-segment and compositional, then leave explicit extension points for OpenCV enrichment without blocking the live path.

## Architecture Changes

### 1. Planning contract stays stable

`PromptPackage.segment_prompts` remains the canonical segment plan.

No new planner schema is required for the first pass. The worker should:

- read every segment in order,
- preserve `duration_seconds`,
- preserve prompt order,
- use `provider_preferences=["flow"]` for this lane.

### 2. Generation worker becomes multi-segment aware

`core/workers/videogen_worker.py` should stop reducing the prompt package to `segment_prompts[0]`.

Instead it should:

- validate the full `PromptPackage`,
- build an ordered segment list from all segments,
- pass that full segment structure into `SceneChainPipeline.generate_chained(...)`,
- persist each downloaded/generated segment under a generated-stage run directory,
- keep `video_asset_uri` pointed at a generated-stage artifact only,
- and never claim ownership of the publish-ready final asset.

The worker should also preserve a machine-readable trace of segment outputs so later stages can inspect them without mutating the planner or review typed contracts.

For this lane, generation should be fail-fast:

- stop on the first generation or download failure,
- do not spend credits on later segments once the run is already invalid,
- return a stage failure instead of degraded partial output.

Recommended storage shape:

- `run_<id>/generated/seg0.mp4`
- `run_<id>/generated/seg1.mp4`
- `run_<id>/generated/seg2.mp4`
- `run_<id>/generated/chain_manifest.json`

`chain_manifest.json` is the explicit handoff contract between generation and edit for this first pass. It should contain, at minimum:

- ordered segment file paths,
- ordered prompts,
- per-segment durations,
- total target duration,
- model/provider summary,
- and any lightweight probe-ready metadata that can be derived without changing typed planner/review models.

### 3. Composition becomes a first-class edit-stage responsibility

The edit stage should stop behaving like "thumbnail extraction only".

`core/pipeline/edit_service.py` should:

- accept the generated asset path plus `run_id`, then resolve `generated/chain_manifest.json` by convention,
- normalize each segment for vertical output,
- compose multiple segments into one final video via `VideoComposer`,
- optionally add transitions only when safe and deterministic,
- emit `edited/final.mp4`,
- emit `edited/thumbnail.png`.

The generation worker persists raw segment files plus the manifest. The edit stage owns the first publish-ready composition output and is the only stage allowed to promote `video_asset_uri` from generated-stage material to `edited/final.mp4`.

### 4. OpenCV should assist, not replace, FFmpeg composition

OpenCV is useful here, but should not become the primary muxing/composition engine.

Recommended first-pass OpenCV duties:

- probe width/height/frame count,
- sample a representative frame,
- run basic face detection heuristics,
- choose crop preference or fallback mode for vertical normalization,
- expose quality metadata for review.

Recommended FFmpeg duties:

- concat,
- transitions,
- resize/crop execution,
- thumbnail extraction fallback,
- final MP4 writing.

### 5. Review should judge the composed output

The review stage should evaluate the final stitched asset, not a single generated segment.

That means review should prefer:

- `edited/final.mp4`
- plus generated thumbnail and any OpenCV probe metadata

The review gate should be allowed to request regeneration when the composed video is structurally weak, but it should not mistakenly review a first segment while ignoring the rest of the chain.

## Data and Contract Changes

The first pass should avoid schema churn if possible.

Prefer an explicit file-based stage handoff instead of mutating existing strict JSON contracts.

For the first pass:

- leave `PromptPackage` and `ReviewReport` typed contracts unchanged,
- persist generated-stage details in `run_<id>/generated/chain_manifest.json`,
- allow edit to discover that manifest via `run_id`,
- keep `video_asset_uri` on a generated-stage artifact until edit succeeds,
- then overwrite `video_asset_uri` with `edited/final.mp4`,
- and use `thumbnail_asset_uri` for the composed thumbnail.

This avoids schema churn while still creating an explicit handoff contract. A later pass can promote the manifest into a dedicated DB field if repeated consumers emerge.

## Error Handling

### Generation failures

- If one segment fails, the run should fail the generation stage unless the design explicitly supports degraded output.
- For the live lane, prefer fail-fast over silently producing a one-segment video.
- `SceneChainPipeline` therefore needs an explicit stop-on-first-error mode for this lane.

### Composition failures

- If composition fails after segments were generated, keep the persisted segment files for debugging.
- Record a distinct error code such as `edit_compose_failed`.

### OpenCV probing failures

- OpenCV probe failure should not block composition when FFmpeg-only fallback is possible.
- Log the probe failure, record a soft warning, and continue with deterministic center-crop behavior.

## Testing Strategy

### Unit tests

- generation worker uses all `segment_prompts`, not only the first one
- generation worker preserves per-segment durations when invoking scene-chain generation
- generation worker enables stop-on-first-error for the Flow live lane
- generation worker persists a chain manifest and stage output paths
- edit service composes multiple segments into one final output
- edit service resolves the generated manifest by `run_id`
- edit service falls back cleanly when OpenCV probe fails
- review worker evaluates the composed asset path

### Integration tests

- mocked `content_run` happy path with three planned segments reaches a composed `final.mp4`
- generated segment outputs are persisted
- the final artifact path differs from the first raw generated segment path

### Live smoke target

For the live Flow lane, success means:

- at least 2 generated segments,
- one composed `final.mp4`,
- one thumbnail,
- and a run that reaches review on the composed output.

## Risks

- Flow generation time increases linearly with segment count,
- multi-segment live runs consume more credits,
- transition logic can become brittle if segment durations vary too much,
- OpenCV probing may produce noisy crop hints on tool/restoration footage,
- current JSON field usage may become too crowded if we overpack manifest data.

## Rollout

### Phase 1

- wire multi-segment generation,
- compose final MP4,
- keep OpenCV limited to probe/thumbnail helpers,
- verify on the restoration lane.

### Phase 2

- add smarter crop decisions,
- add richer quality metadata,
- revisit transcript/caption generation.

## Acceptance Criteria

The design is considered implemented when:

- a live restoration `content_run` uses multiple planned segments,
- the generated lane produces more than one segment file,
- the edit stage emits a composed `final.mp4`,
- review sees the composed asset,
- and focused regression tests cover the new worker/edit behavior.
