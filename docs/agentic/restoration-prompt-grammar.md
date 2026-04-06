# Restoration Prompt Grammar

## Required Prompt Layers
1. Subject layer:
   The object, room, or vehicle being restored.
2. State layer:
   The current condition and continuity from the prior segment.
3. Action layer:
   The visible restoration work happening in this phase.
4. Timelapse layer:
   Explicit accelerated, compressed, or fast-motion progression cues.
5. Continuity layer:
   Same project, same object identity, same restoration arc.
6. Audio layer:
   Native satisfying process sounds.
7. Shot discipline layer:
   Mobile-friendly framing with clean visual focus.

## Required Guardrails
- Include `no narration`.
- Include timelapse/process language such as `timelapse`, `accelerated`, `fast-motion`, or `progression`.
- Include explicit native audio intent.
- Keep one primary subject only.
- Show visible process, not a static end state.

## Beat-Sheet Fields
- `subniche`
- `concept`
- `subject`
- `material`
- `damage_profile`
- `condition_start`
- `finish_state`
- `final_reveal_style`
- `total_duration_seconds`
- `phases`

## Phase Rule
- Canonical order:
  - `discovery`
  - `deep_cleaning`
  - `repair_or_rebuild`
  - `refinement_or_polish`
  - `final_reveal`
- Shorter formats may compress phases but must preserve the order.
