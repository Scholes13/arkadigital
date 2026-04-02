# Restoration Timelapse Playbook

## Core Niche Model
- Parent niche: `restorasi`
- Launch subniches:
  - `restorasi:renovasi-rumah`
  - `restorasi:restorasi-mobil`
  - `restorasi:restorasi-objek-kecil`

## Workflow Rule
1. Start from a structured beat sheet, not a freeform prompt.
2. Build 3, 4, or 5 ordered phases based on concept complexity.
3. Convert each phase into a Flow `ShortSegmentSpec`.
4. Use last-frame continuity after the first segment so the project feels like one continuous restoration.
5. Validate prompt guardrails before generation.
6. Validate timing after generation so the finished short stays close to the planned runtime.
7. Persist artifacts for later learning and review.

## Content Rule
- Visual-only.
- No narration or dialogue.
- Native satisfying audio cues are required in every phase.
- The viewer should see visible progression, not just before/after states.
- The final short should feel like one restoration project, not a compilation.

## Duration Rule
- `15s` => 3 phases, typically for compact object restorations.
- `20s` => 4 phases, typically for room or area renovations.
- `30s` => 5 phases, typically for more complex car restorations.

## Learning Rule
- Track every published post under the concrete subniche key.
- Roll subniche results up into the parent `restorasi` playbook.
- Historical account performance should outweigh external trend signals when ranking future batches.
