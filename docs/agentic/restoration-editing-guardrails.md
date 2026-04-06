# Restoration Editing Guardrails

## Editing Rule
- Keep the restoration order intact.
- Cut only at major phase boundaries.
- Preserve the sense of one project unfolding over time.
- Prefer smooth time-compressed progression over flashy montage behavior.

## Timing Rule
- The planned runtime is not advisory; validate it after generation.
- If Flow returns segments that are too slow or too long, use runner-level trim or speed adjustment.
- Accept small deviation, but flag larger drift for review.

## Continuity Rule
- Every segment after the first should start from the prior segment's last frame.
- Do not introduce subject swaps, camera resets, or unrelated insert shots.

## Audio Rule
- Native process audio is part of content quality, not a post-hoc extra.
- Speed adjustments may temporarily prioritize timing correctness over audio preservation, but the workflow should still prefer clips with strong native audio.
