# Restoration Timelapse Engine Design

## Goal

Build a Flow-first content system for the `restorasi` niche that can generate mobile-first, visual-only, satisfying restoration timelapse videos using 100% AI generation, AI prompt planning, and AI-guided editing decisions.

The first release should:

- treat `restorasi` as one parent niche with three active subniches:
  - `renovasi-rumah`
  - `restorasi-mobil`
  - `restorasi-objek-kecil`
- produce vertical `9:16` videos for TikTok and YouTube Shorts from the same generation pipeline
- support adaptive target durations of `15`, `20`, or `30` seconds based on the planned restoration beats
- generate videos that feel like accelerated timelapse restoration rather than disconnected process clips
- include satisfying native audio cues in the Flow prompts without voice narration
- learn from account performance over time, with stronger weighting on the account's own historical data than on external trend signals

## Product Direction

The current AI video workflow is better suited to visually legible transformation than to character-heavy cinematic storytelling. The design should therefore pivot from open-ended scene generation toward a constrained restoration format:

- clear initial state
- visible progression
- satisfying cleaning / repair / rebuild actions
- strong final reveal

The system should not attempt to make every video feel unique in structure. Instead, it should keep a stable restoration grammar and vary:

- subject type
- material
- level of damage or dirt
- restoration actions
- finish quality
- camera distance and pacing
- audio cues

This should improve consistency, reduce prompt drift, and make performance learning easier to interpret.

## Data Model Decision

The implementation should treat niche data as hierarchical even though the current tracker and playbook code are flat today.

### Canonical key strategy

- parent niche key: `restorasi`
- subniche keys:
  - `restorasi:renovasi-rumah`
  - `restorasi:restorasi-mobil`
  - `restorasi:restorasi-objek-kecil`

### Aggregation rule

The implementation should extend tracking and playbook aggregation so that:

- each generated post is tracked against a concrete subniche key
- subniche playbooks are built from direct subniche performance
- the parent `restorasi` playbook is built as an aggregate rollup of all restoration subniches

This keeps the data model explicit and avoids overloading one flat `niche_id` field with two incompatible meanings.

## Supported Niche Structure

### Parent niche

- `restorasi`

### Active subniches

- `renovasi-rumah`
- `restorasi-mobil`
- `restorasi-objek-kecil`

The parent niche should own shared strategy, while each subniche should keep its own prompt vocabulary, subject catalog, and performance slice. This allows the system to learn both:

- what works broadly for restoration content
- what works specifically for house, car, or object restoration

## Primary Workflow

The system should run in an exploration-first mode during the initial phase.

Instead of aggressively optimizing toward one winner immediately, it should produce a healthy volume of similar-but-not-identical restoration videos across the three subniches, then use weekly and monthly evaluation windows to decide which subniche deserves more or less volume.

### Batch flow

1. Select candidate subjects across the three active subniches.
2. Score each subniche using combined historical and market signals.
3. Allocate generation slots across all three subniches, with a heavier bias toward stronger performers but without early hard elimination.
4. Generate a restoration beat sheet for each selected concept.
5. Convert the beat sheet into Flow-compatible chained prompts.
6. Generate the video with Flow using chained state continuity.
7. Publish to supported platforms using the same core video asset.
8. Track metrics and aggregate them back into niche and subniche playbooks.
9. Adjust future prompt selection, subject allocation, and pacing using the updated playbooks.

## Content Format

### Core style

- vertical `9:16`
- mobile-first framing
- visual-only
- no narration
- satisfying native audio
- realistic or semi-cinematic restoration timelapse
- strong visible transformation inside each segment

### Required viewer experience

The final video should feel like a compressed restoration process, not a slideshow of steps. Each segment should show time-accelerated change within the shot, as if the restoration is happening at `10x` or faster.

That means the prompts must ask for:

- visible progress within the segment
- multiple micro-actions inside one coherent restoration phase
- time-compressed transformation
- smooth continuity from one phase to the next

### Example transformation beats

- abandoned room becomes clean and habitable
- oxidized car body becomes polished and repaired
- dusty wooden cabinet becomes sanded, repaired, and varnished
- rusty mechanical object becomes cleaned and restored

## Restoration Beat Sheet

Every video should be planned from a structured beat sheet rather than freeform prompts.

### Required beat sheet fields

- `parent_niche`
- `subniche`
- `subject`
- `condition_start`
- `damage_profile`
- `restoration_steps`
- `finish_state`
- `audio_cues`
- `duration_plan`
- `segment_plan`
- `final_reveal_style`

### Canonical restoration phases

The system should use a stable sequence of phases and compress or expand them based on duration:

1. `discovery`
2. `deep_cleaning`
3. `repair_or_rebuild`
4. `refinement_or_polish`
5. `final_reveal`

### Duration adaptation

- `15s`: combine phases into 3 larger segments, usually `before -> process -> reveal`
- `20s`: use 4 balanced segments
- `30s`: use 5 more explicit phases

The system should choose duration according to how many meaningful restoration beats are needed for the selected subject.

### Segment duration control

The implementation must not assume that the current Flow runner already supports beat-aware segment lengths.

Instead, the system should introduce an explicit `segment_plan` with target timing per segment, then enforce that timing through one or both of these mechanisms:

- pass target segment duration into the Flow generation interface when supported
- trim, compress, or speed-adjust generated segments during composition when Flow returns a longer-than-needed clip

This means adaptive total duration is a planning and composition responsibility, not a vague prompt-only intention.

## Flow Chaining Model

The implementation should use the existing Flow chain capability as the default generation path.

### Continuity requirement

After each generated segment, the system should extract the last frame and reuse it as the uploaded start image for the next segment. The resulting chain should preserve:

- subject identity
- restoration progress state
- general camera continuity
- surface condition continuity

This continuity rule is critical for restoration content. Without it, the video will feel like multiple unrelated attempts rather than one project progressing over time.

### Segment behavior

Each segment should represent one major restoration phase, but within that phase the prompt should explicitly request multiple visible micro-actions and time-compressed progress.

The system should prefer:

- accelerated in-shot changes
- progression within a segment
- stable object identity
- clean transition between phases

It should avoid:

- unrelated scene jumps
- drastic identity changes
- “before” and “after” with no visible process
- random cinematic inserts that do not serve the restoration

### Timelapse acceleration policy

The system should use a two-layer approach for the timelapse feel:

1. `prompt-first acceleration`
   - prompts explicitly request accelerated, time-compressed, in-shot transformation
2. `edit-assisted acceleration`
   - when generated motion feels too slow or too literal, the composition layer may apply speed-up or time-compression during post-processing to preserve the timelapse character

The product goal is not literal real-time process footage. The final viewer experience should still read as compressed restoration progress even if the underlying generation requires post-process pacing support.

## Prompt Grammar

Prompt generation should be constrained by a reusable grammar rather than open-ended creative writing.

### Prompt layers

Each segment prompt should include:

1. `subject layer`
   - what is being restored
2. `state layer`
   - current progress state carried from the previous segment
3. `action layer`
   - what restoration actions visibly happen in this phase
4. `timelapse layer`
   - explicit acceleration / time-compressed progress cues
5. `continuity layer`
   - maintain same subject, same project, same visual identity
6. `audio layer`
   - satisfying native sound cues
7. `shot discipline layer`
   - framing and pacing appropriate for mobile vertical viewing

### Audio prompt requirements

Every restoration prompt should include native sound design intent, such as:

- water spray
- grime removal
- brushing
- sanding
- scraping
- polishing
- tool clicks
- metal handling
- paint or coating passes
- gentle reveal swell at the finish

The prompts should explicitly avoid spoken narration and dialogue.

### Prompt quality guardrails

The prompt builder should reject or revise prompts that:

- describe only static end states
- skip visible process
- introduce too many simultaneous subjects
- break continuity with the prior state image
- ask for generic montage energy instead of restoration progression
- omit native audio intent

## AI Editing Rules

The “editor AI” in this system should not behave like an unconstrained montage editor. It should be a structured pacing and sequencing layer.

### Enforcement location

These rules should be enforced by a restoration-specific orchestration layer that sits above the current Flow chain runner and above the final composition call.

In practical terms, the implementation should:

- use the Flow chain runner for continuity generation
- use a restoration-specific planner or controller for beat ordering and segment validation
- extend or wrap `VideoComposer` / `VideoEditor` for timing cleanup, safe cuts, and optional speed adjustment

The system should not rely on raw `VideoComposer.compose()` alone to infer restoration logic.

### Editing responsibilities

- preserve restoration order
- keep progression legible
- ensure cuts only happen at major phase boundaries
- preserve the feeling of one project unfolding over time
- avoid random cuts that hide weak generation

### Editing rules

- do not cut away from an unfinished phase before a visible state change occurs
- do not shuffle phase order
- do not insert reveal footage before the process is established
- do not over-fragment a phase into noisy micro-cuts
- do preserve the strongest visible transformation moments

### Composition rules

The final composed video should feel like:

- one restoration project
- one coherent timelapse arc
- multiple accelerated phases
- a satisfying reveal payoff

It should not feel like:

- a compilation
- a generic aesthetic montage
- several unrelated AI clips

### Audio policy

For MVP, audio should be `native-first`.

That means:

- prompts should explicitly request satisfying native restoration audio inside Flow
- generated clips should be checked for usable audio presence and fit
- stock or manually layered fallback audio is not required for first pass

If native audio is missing or materially weak, the clip should be treated as lower quality and subject to regeneration, reduction in use, or later fallback work in a future phase.

## Subniche Selection and Ranking

The selection system should combine:

- `historical_account_score`
- `market_trend_score`
- `freshness_bonus`

### Weighting principle

Historical account performance should dominate. External trend data should help discovery and tie-breaking, but should not override consistent account-specific evidence too early.

### Exploration phase behavior

During the early phase, all three subniches remain active. The system should bias volume, not make hard all-or-nothing decisions immediately.

### Suggested state model

- `active`
- `reduced`
- `dormant`

This avoids permanent elimination from thin data and supports periodic retesting.

## Learning Loop

The current repository already includes the foundations for:

- trend collection
- performance tracking
- playbook building
- memory injection

The new workflow should build on these pieces rather than bypass them.

### Metrics the system should learn from

- views
- likes
- comments
- shares
- engagement rate
- completion or retention proxy if available
- performance by duration bucket
- performance by subniche
- performance by restoration subject category
- performance by restoration action pattern

### Learning outputs

The system should gradually produce playbooks that answer questions such as:

- which subniche currently performs best on this account
- which duration performs best
- which subject types convert best
- which restoration actions are most satisfying to viewers
- which reveal style works best
- which posting windows are strongest

## Agent Consistency Assets

The implementation must include durable written guidance so the workflow remains stable across sessions and agent runs.

### Required documentation outputs

1. A restoration strategy spec describing the content system.
2. Agent-facing rules that define the restoration timelapse workflow.
3. A prompt playbook for the three subniches.
4. A scoring playbook for subniche allocation and reduction.
5. An editing guardrail playbook that prevents random cuts and continuity loss.

### Expected file types

The implementation should create or update repo-local `.md` guidance files rather than relying on conversational memory. The exact file paths can be finalized in implementation planning, but the outputs should include:

- a durable strategy/design document
- one or more agent rules/playbook markdown files
- a prompt vocabulary reference by subniche
- a restoration beat grammar reference

### Recommended file targets

To reduce drift, the implementation should prefer explicit repo-local paths such as:

- `docs/agentic/restoration-timelapse-playbook.md`
- `docs/agentic/restoration-subniche-scoring.md`
- `docs/agentic/restoration-prompt-grammar.md`
- `docs/agentic/restoration-editing-guardrails.md`

### Purpose of the playbooks

These files should ensure agents consistently remember:

- restoration is one parent niche with three active subniches
- the content is visual-only with native satisfying audio
- Flow chaining must use last-frame continuity
- the style is timelapse restoration, not montage storytelling
- editing must stay logically ordered and clean
- ranking is driven more by account history than external trends

## Architecture Impact

The implementation should prefer extending the existing Flow-backed generation path instead of creating a parallel video system.

Likely impact areas include:

- Flow-oriented prompt planning
- Flow chain runner behavior
- restoration-specific creative packaging
- performance scoring by subniche and duration
- memory / playbook context generation
- agent-facing docs and playbooks

The design should avoid reactivating deprecated Sora-specific logic and should treat Flow as the primary runtime for this feature.

## Risks

### Risk: AI output still feels too synthetic

Mitigation:

- constrain prompts tightly around restoration grammar
- emphasize progression and material change
- preserve continuity using last-frame chaining
- learn from actual account performance, not only external inspiration

### Risk: videos become repetitive

Mitigation:

- vary subjects, materials, damage profiles, and finish styles
- keep the structural grammar stable while varying content details
- explore several restoration action combinations inside each subniche

### Risk: subniche elimination happens too early

Mitigation:

- use `active / reduced / dormant` instead of immediate removal
- evaluate on weekly and monthly windows
- preserve a freshness bonus for periodic retesting

### Risk: editing hides poor generation with random cuts

Mitigation:

- make editing rule-based
- tie cuts to beat transitions
- reject videos where progression is not visually legible

## Success Criteria

The feature is successful when:

- the system can generate coherent restoration timelapse videos in all three subniches
- each video feels like one continuous restoration project
- audio cues are present and satisfying without narration
- prompt continuity is preserved across chained segments
- the system can learn from posted performance and adjust future output
- agents have durable markdown rules and playbooks to reproduce the workflow consistently

## Out of Scope For First Pass

- hybrid workflows mixing generated and real footage
- narration-first educational formats
- open-ended cinematic story generation
- subniche expansion beyond the first three restoration lanes
- fine-tuning or weight training of video models

The system should learn through prompt selection, prompt refinement, and volume allocation rather than model training.
