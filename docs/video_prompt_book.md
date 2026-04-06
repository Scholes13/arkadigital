# Video Prompt Book

## Goal

Keep Arka's generated-video prompts consistent, provider-friendly, and easy to revise.

For the current live lane, Arka should use:

- structured JSON internally for planning and orchestration,
- plain natural-language shot prompts for the video model itself,
- and stable continuity wording across chained segments.

## Core Rule

Do not send raw JSON as the video model prompt.

Instead:

1. planner returns a typed JSON `PromptPackage`,
2. each `segment_prompts[].prompt` is a plain-text shot prompt,
3. provider config stays outside the prompt text.

## Prompt Transport Contract

Treat prompt generation as a two-step render pipeline:

1. `PromptPackage` stores structured planning data and revision hints,
2. `render_provider_prompt(segment)` converts only the shot-relevant fields into plain natural language.

For Arka this means:

- JSON is for planners, retries, QA, and memory
- plain text is for Flow and other video providers
- rendering rules should be deterministic so retries change only the intended field

## Shot Formula

Use this formula inside each segment prompt:

`[Cinematography] + [Subject] + [Action] + [Context] + [Style & Ambiance]`

Optional additions:

- `Audio` when the provider supports audio generation,
- short `Dialogue` only when it fits the segment duration,
- light negative constraints when they can be phrased positively and clearly.

## Research-Backed Prompt Anatomy

Across current official guidance for Google Veo and OpenAI Sora, the most reliable prompts share the same backbone:

- clear subject
- visible action
- concrete scene context
- camera or framing language
- mood, texture, lighting, or pacing cues

For Arka that means:

1. keep the internal planning object structured,
2. convert each segment into a short shot-direction prompt,
3. add timing, audio, or negative constraints only when they materially improve the shot.

## Segment Rules

- one clear shot idea per segment
- one primary camera move per segment
- one main subject action per segment
- use concrete visible nouns and verbs
- keep timing believable for the segment duration
- describe timing only when it helps pacing, such as `slow reveal`, `quick cut`, or `wide to close`
- preserve continuity across segments by reusing the same object, character, environment, and lighting language
- avoid vague wording like `cinematic`, `beautiful`, or `epic` unless followed by concrete details
- avoid packing multiple scene changes into one prompt
- prefer short iterative improvements over one overloaded mega-prompt
- limit moving parts in a single shot; fewer characters and simpler motion improve fidelity

## Provider Parameter Rules

- keep aspect ratio, duration, seed, model family, and number of variations outside the prompt text
- prefer provider params over prose for hard controls like `9:16`, duration, or seed
- when continuity matters across multiple scenes, reuse the same seed when the provider supports it
- do not restate source-image details in image-to-video prompts; use the prompt for motion, camera movement, and environmental change only

## Audio Rules

- if dialogue is needed, keep it brief and natural
- label speakers only when multiple speakers are present
- use short ambient cues when silence would make pacing unclear
- do not ask for long speeches in short clips
- when audio is optional, describe it in a separate short sentence or phrase, not embedded in a long run-on prompt

## Negative Constraint Rules

- use negative constraints sparingly
- keep them concrete, short, and visual
- prefer `clean frame, no extra tools entering shot` over a long `do not` paragraph
- avoid stacking many negatives into a single segment prompt

## Continuity Rules

- reuse the same core subject description across all segments
- keep palette and lighting anchors stable unless the story intentionally changes them
- keep environment logic stable
- edit prompts should describe only the change, not rewrite the whole shot

## Iteration Rules

- first pass: lock subject, action, context, and framing
- second pass: refine pacing, texture, and audio
- third pass only if needed: add one or two constraints for continuity or cleanup
- if a segment fails, revise the smallest possible part instead of rewriting the entire chain

## Internal JSON Shape

Arka planning should keep using:

```json
{
  "working_title": "string",
  "hook": "string",
  "visual_concept": "string",
  "segment_prompts": [
    {
      "segment_index": 1,
      "duration_seconds": 8,
      "prompt": "plain natural-language shot prompt"
    }
  ],
  "provider_preferences": ["flow"],
  "duration_target_seconds": 30,
  "caption_intent": "string",
  "youtube_title": "string",
  "youtube_description": "string",
  "youtube_tags": ["string"],
  "review_focus_points": ["string"]
}
```

Recommended internal segment extension:

```json
{
  "segment_index": 1,
  "duration_seconds": 8,
  "prompt": "plain natural-language shot prompt",
  "intent": "hook_reveal",
  "timing_hint": "wide to medium reveal over one continuous beat",
  "audio_hint": "light metal scrape and workshop hum",
  "continuity_anchor": "same vise, same workbench, same workshop lighting"
}
```

Notes:

- `prompt` is the provider-facing text
- helper fields stay internal and should not be serialized as raw JSON into the provider prompt
- use helper fields to guide retries and revisions without bloating the provider prompt

Suggested render logic:

```text
render_provider_prompt(segment):
  base = [camera, subject, action, context, style]
  add timing only when it improves pacing
  add audio only when the provider supports it
  add 0-2 negative constraints only when cleanup is needed
  return concise natural-language shot direction
```

## Recommended Segment Template

```text
Camera: [framing + angle + motion].
Subject: [main focal subject].
Action: [one clear visible action beat].
Context: [environment, continuity, and spatial cues].
Style & ambiance: [lighting, texture, mood, palette, optional audio cue].
```

## Example

```text
Camera: tight macro shot with a slow push-in.
Subject: a rusted cast-iron vise clamped to an old wooden workbench.
Action: rust flakes crack away as the jaw shifts for the first time.
Context: cluttered restoration workshop, metal dust on the bench, same object continuity for a 9:16 short.
Style & ambiance: tactile industrial realism, dramatic workshop light, sharp texture detail, faint metal scrape and room hum.
```

## Anti-Patterns

- raw JSON or markdown blocks as the actual model prompt
- multiple unrelated shots in one segment
- vague action like `something cool happens`
- unstable character or object wording between segments
- long dialogue in a 4-8 second shot
- prompting for camera, action, palette, and environment changes all at once during edit

## Current Lane Guidance

- live generated-video lane: `flow`
- aspect ratio default: `9:16`
- segment duration target: `4-10` seconds per shot unless a specific beat needs more time
- prefer short chained segments over one overloaded long prompt
- for text-to-video, keep each segment to one visible beat
- for image-to-video, keep the segment prompt motion-first instead of re-describing the frame

## External Guidance

Current official guidance is directionally consistent across providers:

- Google Veo guidance emphasizes plain-language prompts built from `subject`, `action`, scene/context details, camera/framing language, and style/lighting cues.
- Google Veo best practices also recommend reusing the same character description and the same seed for continuity across multiple scenes when that consistency matters.
- For image-to-video, Google Veo specifically recommends prompting for motion only, because the image already defines subject, lighting, and style.
- OpenAI Sora guidance recommends starting with the core intent, then iterating by adding camera, motion, pacing, and audio detail rather than overloading the first prompt.
- OpenAI Sora guidance also explicitly warns that fewer characters and simpler motion improve reliability.

Practical rule for Arka:

- planner may stay JSON-heavy,
- provider prompt should stay shot-like, concrete, and human-readable,
- one segment should usually correspond to one visual beat,
- and continuity should be handled through stable internal fields plus provider params, not by dumping JSON into the model prompt.

Official references:

- Google Veo guidance: [Vertex AI video prompt guide](https://cloud.google.com/vertex-ai/generative-ai/docs/video/video-gen-prompt-guide)
- Google Veo best practices: [Best practices for Veo on Vertex AI](https://cloud.google.com/vertex-ai/generative-ai/docs/video/best-practice)
- OpenAI Sora guidance: [Creating videos with Sora](https://help.openai.com/en/articles/12460853-creating-videos-with-sora)
- OpenAI Sora app guidance: [Getting started with the Sora app](https://help.openai.com/en/articles/12456897-getting-started-with-the-sora-app)
