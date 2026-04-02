# Restoration Timelapse Engine Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Flow-first restoration timelapse workflow that can plan, generate, score, and learn across the three launch restoration subniches while keeping agent guidance and verification durable.

**Architecture:** Extend the existing Flow short runner instead of introducing a parallel video stack. The implementation adds a restoration-specific planner/controller on top of a beat-aware Flow chain runner, then extends the learning bridge so subniche data can roll up into a parent restoration playbook while agent-facing markdown playbooks keep future runs consistent.

**Tech Stack:** Python 3, pytest, existing Flow API client, OpenCV, ffmpeg fallback composition, dataclasses, repository agent memory/playbook utilities

---

## File Map

### Existing files to modify
- `docs/exec_plans.md`
  - Track the active restoration timelapse work, risks, and verification expectations.
- `core/agent/__init__.py`
  - Export restored baseline modules plus the new restoration agent surface.
- `core/agent/analyzer_bridge.py`
  - Sync both leaf subniche playbooks and the parent `restorasi` rollup into shared memory.
- `core/analyzers/learning.py`
  - Add restoration-aware rollup support and recommendation/context fields without breaking flat niche usage.
- `core/analyzers/performance.py`
  - Add helper methods for parent/child niche relationships and ranking inputs while preserving current tracker APIs.

### New backend files
- `core/agent/external_fact_source.py`
  - Restore the missing educational fact source used by the existing educational shorts agent and tests.
- `core/agent/flow_short_runner.py`
  - Restore the missing Flow runner, then extend it with segment specs, target durations, and optional time-compression metadata.
- `core/agent/restoration_timelapse_agent.py`
  - New end-to-end restoration agent that plans beats, calls the Flow runner, persists artifacts, and records publish/tracking metadata.
- `core/agent/restoration_timelapse_schema.py`
  - Dataclasses for restoration concepts, beat sheets, segment specs, subniche scoring, and run results.
- `core/agent/restoration_timelapse_library.py`
  - Prompt vocabulary, subjects, actions, damage profiles, audio cues, and duration defaults for the three launch subniches.
- `core/agent/restoration_timelapse_scorer.py`
  - Combine account history, external trend hints, and freshness bonuses with historical weight dominant.

### New docs and runnable entrypoint
- `docs/agentic/README.md`
  - Restore the missing agentic docs index in this clean worktree and reference the new restoration playbooks.
- `docs/agentic/restoration-timelapse-playbook.md`
  - Durable workflow rules for the restoration niche, continuity, duration, and learning loop.
- `docs/agentic/restoration-prompt-grammar.md`
  - Prompt grammar for beat sheets, audio cues, and timelapse constraints.
- `docs/agentic/restoration-subniche-scoring.md`
  - Ranking rules for `active`, `reduced`, and `dormant` subniche states.
- `docs/agentic/restoration-editing-guardrails.md`
  - Editing rules that prevent random cuts and enforce visible progression.
- `scripts/run_restoration_timelapse_agent.py`
  - Simple local runner for trialing the restoration workflow without wiring new UI first.

### Tests to add or update
- `tests/core/agent/test_flow_short_runner.py`
  - Restore baseline Flow runner coverage, then add beat-aware duration/composition assertions.
- `tests/core/agent/test_educational_shorts_agent.py`
  - Confirm the restored baseline educational agent passes again.
- `tests/core/agent/test_restoration_timelapse_agent.py`
  - Cover restoration planning, duration adaptation, continuity chaining, artifact output, and tracking.
- `tests/core/agent/test_restoration_timelapse_scorer.py`
  - Cover historical weighting, trend influence, and freshness handling.
- `tests/core/agent/test_analyzer_bridge.py`
  - Extend coverage for restoration parent rollup sync.
- `tests/core/analyzers/test_learning.py`
  - Cover parent playbook aggregation.
- `tests/core/analyzers/test_performance.py`
  - Cover parent/subniche helpers and ranking inputs.

## Chunk 1: Baseline Repair And Beat-Aware Flow Runner

### Task 1: Restore the missing educational Flow support modules

**Files:**
- Create: `core/agent/external_fact_source.py`
- Create: `core/agent/flow_short_runner.py`
- Create: `tests/core/agent/test_flow_short_runner.py`
- Modify: `core/agent/__init__.py`
- Test: `tests/core/agent/test_educational_shorts_agent.py`

- [ ] **Step 1: Restore the failing baseline tests as explicit regression coverage**

```python
def test_importing_core_agent_exports_restored_flow_modules():
    from core.agent import EducationalFactSource, FlowShortRunner
    assert EducationalFactSource is not None
    assert FlowShortRunner is not None
```

- [ ] **Step 2: Verify the clean worktree really is missing the baseline modules**

Run: `Test-Path core/agent/external_fact_source.py; Test-Path core/agent/flow_short_runner.py`
Expected: `False` for both in the current clean worktree; if both become `True` before implementation, skip this task and keep the baseline tests as regression coverage only

- [ ] **Step 3: Run the failing baseline agent tests**

Run: `pytest tests/core/agent/test_educational_shorts_agent.py -q`
Expected: FAIL with `ModuleNotFoundError` for `core.agent.external_fact_source`

- [ ] **Step 4: Restore the missing modules with the current expected APIs**

```python
class EducationalFactSource:
    async def fetch_source_document(self, subniche: str, topic: str | None = None) -> SourceDocument: ...


class FlowShortRunner:
    async def run(self, title: str, prompts: list[str]) -> ShortRunResult: ...
```

- [ ] **Step 5: Run the restored baseline tests**

Run: `pytest tests/core/agent/test_flow_short_runner.py tests/core/agent/test_educational_shorts_agent.py -q`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add core/agent/__init__.py core/agent/external_fact_source.py core/agent/flow_short_runner.py tests/core/agent/test_flow_short_runner.py tests/core/agent/test_educational_shorts_agent.py
git commit -m "fix: restore flow short agent support modules"
```

### Task 2: Make the Flow runner beat-aware for adaptive timelapse duration

**Files:**
- Modify: `core/agent/flow_short_runner.py`
- Modify: `tests/core/agent/test_flow_short_runner.py`
- Test: `tests/core/agent/test_flow_short_runner.py`

- [ ] **Step 1: Write failing tests for segment specs, duration hints, and composition fallback**

```python
@pytest.mark.asyncio
async def test_flow_short_runner_passes_duration_targets_and_reuses_last_frame():
    result = await runner.run(title="Restore", segments=[spec_a, spec_b])
    assert fake_client.calls[0]["duration_seconds"] == 5
    assert fake_client.calls[1]["start_image_path"].endswith(".png")


def test_compose_final_video_trims_or_speeds_segments_to_match_target_runtime():
    final_path = runner._compose_final_video(segments, "Restore", total_duration_seconds=20)
    assert Path(final_path).exists()
```

- [ ] **Step 2: Run the focused runner tests**

Run: `pytest tests/core/agent/test_flow_short_runner.py -q`
Expected: FAIL because the runner only accepts raw prompts and does not enforce duration targets yet

- [ ] **Step 3: Implement a backward-compatible segment-spec API**

```python
@dataclass
class ShortSegmentSpec:
    prompt: str
    duration_seconds: int
    timelapse_speed: float = 1.0
```

```python
async def run(self, title: str, prompts: list[str] | None = None, segments: list[ShortSegmentSpec] | None = None) -> ShortRunResult:
    ...
```

- [ ] **Step 4: Implement composition fallback for target runtime**

```python
def _compose_final_video(self, segments, title, total_duration_seconds=None):
    # If Flow returns longer clips than planned, trim or speed-adjust during composition.
    # Prefer ffmpeg setpts/atrim-style compression when available, then fall back safely.
```

```python
def test_compose_trims_long_segment_to_target_runtime():
    final_path = runner._compose_final_video(
        segments,
        "Restore",
        total_duration_seconds=12,
    )
    assert Path(final_path).exists()
```

```python
def test_compose_can_speed_up_segment_for_timelapse_feel_even_without_overflow():
    final_path = runner._compose_final_video(
        segments,
        "Restore",
        total_duration_seconds=10,
        prefer_speed_adjustment=True,
    )
    assert Path(final_path).exists()
```

- [ ] **Step 5: Run the focused runner tests again**

Run: `pytest tests/core/agent/test_flow_short_runner.py -q`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add core/agent/flow_short_runner.py tests/core/agent/test_flow_short_runner.py
git commit -m "feat: add beat-aware flow short runner"
```

## Chunk 2: Restoration Agent, Scoring, And Learning Rollups

### Task 3: Add the restoration planner, vocabulary library, and end-to-end agent

**Files:**
- Create: `core/agent/restoration_timelapse_schema.py`
- Create: `core/agent/restoration_timelapse_library.py`
- Create: `core/agent/restoration_timelapse_agent.py`
- Modify: `core/agent/__init__.py`
- Create: `tests/core/agent/test_restoration_timelapse_agent.py`
- Test: `tests/core/agent/test_restoration_timelapse_agent.py`

- [ ] **Step 1: Write failing restoration-agent tests first**

```python
@pytest.mark.asyncio
async def test_restoration_agent_builds_timelapse_segments_with_continuity_and_audio():
    result = await agent.run(subniche="restorasi:restorasi-mobil")
    assert result.creative_package.duration_plan in {15, 20, 30}
    assert "no narration" in result.creative_package.segment_plan[0].prompt.lower()
    assert result.production.segments[1].mode == "i2v"
```

- [ ] **Step 2: Run the new restoration-agent tests**

Run: `pytest tests/core/agent/test_restoration_timelapse_agent.py -q`
Expected: FAIL because the restoration modules do not exist yet

- [ ] **Step 3: Implement the restoration schema and vocabulary library**

```python
RESTORATION_SUBNICHES = {
    "restorasi:renovasi-rumah": {...},
    "restorasi:restorasi-mobil": {...},
    "restorasi:restorasi-objek-kecil": {...},
}
```

- [ ] **Step 4: Implement the restoration agent**

```python
class RestorationTimelapseAgent:
    async def run(self, *, subniche: str | None = None, topic: str | None = None, dry_run_publish: bool = True) -> RestorationAgentRunResult:
        beat_sheet = self._build_beat_sheet(...)
        segment_specs = self._build_segment_specs(beat_sheet)
        production = await self._short_runner.run(title=beat_sheet.title, segments=segment_specs)
```

- [ ] **Step 5: Run the restoration-agent tests**

Run: `pytest tests/core/agent/test_restoration_timelapse_agent.py -q`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add core/agent/__init__.py core/agent/restoration_timelapse_schema.py core/agent/restoration_timelapse_library.py core/agent/restoration_timelapse_agent.py tests/core/agent/test_restoration_timelapse_agent.py
git commit -m "feat: add restoration timelapse agent"
```

### Task 4: Add restoration subniche scoring and parent playbook rollups

**Files:**
- Create: `core/agent/restoration_timelapse_scorer.py`
- Modify: `core/analyzers/performance.py`
- Modify: `core/analyzers/learning.py`
- Modify: `core/agent/analyzer_bridge.py`
- Create: `tests/core/agent/test_restoration_timelapse_scorer.py`
- Modify: `tests/core/agent/test_analyzer_bridge.py`
- Modify: `tests/core/analyzers/test_learning.py`
- Modify: `tests/core/analyzers/test_performance.py`

- [ ] **Step 1: Write failing tests for score weighting and parent restoration rollups**

```python
def test_restoration_scorer_weights_account_history_more_than_market_trends():
    scores = scorer.rank_subniches(history=history, trend=trend)
    assert scores[0].subniche == "restorasi:restorasi-mobil"


@pytest.mark.asyncio
async def test_sync_tracker_playbooks_to_memory_also_writes_parent_restorasi_rollup():
    assert await memory.retrieve("niche:restorasi:playbook") is not None
```

- [ ] **Step 2: Run the focused scoring and analyzer tests**

Run: `pytest tests/core/agent/test_restoration_timelapse_scorer.py tests/core/agent/test_analyzer_bridge.py tests/core/analyzers/test_learning.py tests/core/analyzers/test_performance.py -q`
Expected: FAIL because the scorer and parent rollups are not implemented yet

- [ ] **Step 3: Implement backward-compatible parent/child helpers**

```python
def parent_niche_id(self, niche_id: str) -> str | None:
    return niche_id.split(":", 1)[0] if ":" in niche_id else None
```

```python
def update_playbook_with_rollups(self, niche_id: str) -> NichePlaybook:
    # compute the requested leaf playbook, then optionally compute the parent aggregate
```

- [ ] **Step 4: Implement the restoration scorer**

```python
score = history_score * 0.7 + trend_score * 0.2 + freshness_bonus * 0.1
```

Document these as named tunable constants and mirror the same ratio in `docs/agentic/restoration-subniche-scoring.md` so the weighting is explicit rather than hidden in code.

- [ ] **Step 5: Run the focused scoring and analyzer tests**

Run: `pytest tests/core/agent/test_restoration_timelapse_scorer.py tests/core/agent/test_analyzer_bridge.py tests/core/analyzers/test_learning.py tests/core/analyzers/test_performance.py -q`
Expected: PASS

Add explicit coverage for:
- `test_parent_restorasi_rollup_handles_partial_subniche_data`
- a case where different restoration subniches contribute disjoint metrics but still produce one parent rollup
- `test_dormant_subniche_resurfaces_after_freshness_window`

- [ ] **Step 6: Commit**

```bash
git add core/agent/restoration_timelapse_scorer.py core/analyzers/performance.py core/analyzers/learning.py core/agent/analyzer_bridge.py tests/core/agent/test_restoration_timelapse_scorer.py tests/core/agent/test_analyzer_bridge.py tests/core/analyzers/test_learning.py tests/core/analyzers/test_performance.py
git commit -m "feat: add restoration playbook scoring and rollups"
```

## Chunk 3: Agent Playbooks, Trial Entrypoint, And Verification

### Task 5: Add durable restoration playbooks and a local trial script

**Files:**
- Create: `docs/agentic/README.md`
- Create: `docs/agentic/restoration-timelapse-playbook.md`
- Create: `docs/agentic/restoration-prompt-grammar.md`
- Create: `docs/agentic/restoration-subniche-scoring.md`
- Create: `docs/agentic/restoration-editing-guardrails.md`
- Create: `scripts/run_restoration_timelapse_agent.py`
- Test: `tests/core/agent/test_restoration_timelapse_agent.py`

- [ ] **Step 1: Add a required smoke-style test for the trial entrypoint**

```python
def test_restoration_agent_trial_script_parses_subniche_and_duration_args():
    ...
```

The `docs/agentic/README.md` content must:
- explain the purpose of the directory,
- list the four restoration playbooks,
- reference `docs/architecture.md`, `docs/coding_standards.json`, and `docs/exec_plans.md`,
- stay platform-neutral.

- [ ] **Step 2: Write the durable markdown playbooks**

```md
# Restoration Timelapse Playbook
- parent niche is `restorasi`
- use last-frame continuity on every chained Flow segment after the first
- never add narration
```

- [ ] **Step 3: Add the local runner script**

```python
async def main() -> None:
    agent = RestorationTimelapseAgent()
    result = await agent.run(subniche=args.subniche, dry_run_publish=args.dry_run_publish)
    print(json.dumps({...}, indent=2))
```

- [ ] **Step 4: Run the restoration-agent tests and any entrypoint smoke test**

Run: `pytest tests/core/agent/test_restoration_timelapse_agent.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add docs/agentic/README.md docs/agentic/restoration-timelapse-playbook.md docs/agentic/restoration-prompt-grammar.md docs/agentic/restoration-subniche-scoring.md docs/agentic/restoration-editing-guardrails.md scripts/run_restoration_timelapse_agent.py tests/core/agent/test_restoration_timelapse_agent.py
git commit -m "docs: add restoration agent playbooks"
```

### Task 6: Final verification and review package

**Files:**
- Review: `docs/coding_standards.json`
- Review: `docs/exec_plans.md`
- Review: all files changed in this plan

- [ ] **Step 1: Run the focused backend verification set**

Run: `pytest tests/core/agent/test_flow_short_runner.py tests/core/agent/test_educational_shorts_agent.py tests/core/agent/test_restoration_timelapse_agent.py tests/core/agent/test_restoration_timelapse_scorer.py tests/core/agent/test_analyzer_bridge.py tests/core/analyzers/test_learning.py tests/core/analyzers/test_performance.py -q`
Expected: PASS

- [ ] **Step 2: Run any broader regression sweep justified by touched code**

Run: `pytest tests/core/agent/test_bootstrap.py tests/core/workers/test_workers.py -q`
Expected: PASS

- [ ] **Step 3: Review the changed files against `docs/coding_standards.json`**

```text
Confirm: backend-only scope stayed within ownership boundaries, verification evidence is recorded, and no silent contract drift was introduced.
```

- [ ] **Step 4: Confirm no harness lane drift was introduced**

```text
Review `config/harness_contract.json` and `config/agent_lanes.json` and confirm the implementation did not add new routing assumptions or role-specific docs that conflict with those files.
```

- [ ] **Step 5: Send the completed implementation through reviewer and QA lanes**

```text
Reviewer focus: architecture drift, Flow runner scope, playbook rollups, residual risks.
QA focus: exact commands run, pass/fail evidence, and skipped live Flow dependencies.
```

- [ ] **Step 6: Prepare the user-facing trial summary**

```text
Include: what changed, which tests passed, trial command, and any remaining live-environment risks.
```
