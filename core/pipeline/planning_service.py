from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

from core.pipeline.contracts import PromptPackage
from shared.config import settings

logger = logging.getLogger(__name__)
_UNSET = object()


def _github_copilot_credentials_available() -> bool:
    base = Path.home() / ".config" / "litellm" / "github_copilot"
    return any(
        (base / name).exists()
        for name in ("api-key.json", "access-token.json", "credentials.json")
    )


def _oauth_llm_providers_available() -> bool:
    try:
        from core.agent.oauth_providers import (
            is_antigravity_available,
            is_codex_available,
        )
    except Exception:
        return False
    return is_antigravity_available() or is_codex_available()


def _direct_llm_api_keys_available() -> bool:
    return any(
        (
            settings.OPENAI_API_KEY,
            settings.ANTHROPIC_API_KEY,
            settings.GEMINI_API_KEY,
        )
    )


class PlanningService:
    def __init__(self, brain: Any = _UNSET, *, timeout_seconds: float = 15.0) -> None:
        self._brain = self._build_default_brain() if brain is _UNSET else brain
        self._timeout_seconds = timeout_seconds

    async def build_prompt_package(
        self,
        *,
        topic_input: str,
        lane: str,
        niche_key: str | None = None,
    ) -> PromptPackage:
        if self._brain is None:
            return self._build_fallback_package(
                topic_input=topic_input,
                lane=lane,
                niche_key=niche_key,
            )

        try:
            response = await asyncio.wait_for(
                self._brain.complete(
                    self._build_prompt(topic_input=topic_input, lane=lane),
                    task_type="content_planning",
                    context=self._build_context(niche_key=niche_key, lane=lane),
                    temperature=0.2,
                    max_tokens=1400,
                ),
                timeout=self._timeout_seconds,
            )
        except Exception as exc:  # pragma: no cover - fallback path safety
            logger.warning(
                "Planning brain failed for lane %s topic %r: %s; using fallback package",
                lane,
                topic_input,
                exc,
            )
            return self._build_fallback_package(
                topic_input=topic_input,
                lane=lane,
                niche_key=niche_key,
            )

        content = getattr(response, "content", response)
        package = self._parse_prompt_package(content)
        return self._normalize_prompt_package(package, lane=lane)

    @staticmethod
    def _build_default_brain() -> Any | None:
        if not any(
            (
                _direct_llm_api_keys_available(),
                _oauth_llm_providers_available(),
                _github_copilot_credentials_available(),
            )
        ):
            return None
        try:
            from core.agent.brain import Brain

            return Brain()
        except Exception:  # pragma: no cover - import safety
            return None

    @staticmethod
    def _build_prompt(*, topic_input: str, lane: str) -> str:
        return (
            "Create a compact JSON prompt package for an autonomous short-video pipeline. "
            "Return only JSON with these keys: "
            "working_title, hook, visual_concept, segment_prompts, provider_preferences, "
            "duration_target_seconds, caption_intent, youtube_title, youtube_description, "
            "youtube_tags, review_focus_points. "
            "segment_prompts must be an array of objects with segment_index, duration_seconds, prompt. "
            "Each segment prompt must be plain natural language for a video model, not a nested JSON object. "
            "Use this shot formula inside every segment prompt: "
            "[Cinematography] + [Subject] + [Action] + [Context] + [Style & Ambiance]. "
            "Keep one clear camera move and one clear primary action per segment. "
            "Use concrete visible nouns and verbs, optional short audio cues, and continuity-safe wording. "
            "Describe timing or pacing only when it materially improves the shot, such as a short beat progression or reveal. "
            "Prefer concise iterative prompts over overloaded prompts with too many moving parts. "
            "If a negative constraint is needed, keep it short and concrete instead of a long 'do not' list. "
            "Do not wrap the segment prompt itself in JSON or markdown. "
            f"Lane: {lane}. Topic: {topic_input}."
        )

    @staticmethod
    def _build_context(*, niche_key: str | None, lane: str) -> str:
        niche = niche_key or "general"
        return (
            f"lane={lane}\n"
            f"niche={niche}\n"
            "Optimize for a 9:16 short video with clear hook, concrete visuals, "
            "YouTube-safe metadata, and low ambiguity for downstream workers."
        )

    @staticmethod
    def _parse_prompt_package(raw_content: Any) -> PromptPackage:
        if isinstance(raw_content, bytes):
            raw_content = raw_content.decode("utf-8")

        try:
            payload = json.loads(raw_content) if isinstance(raw_content, str) else raw_content
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid prompt package: {exc}") from exc

        try:
            return PromptPackage.model_validate(payload)
        except Exception as exc:
            raise ValueError(f"Invalid prompt package: {exc}") from exc

    @staticmethod
    def _build_fallback_package(
        *,
        topic_input: str,
        lane: str,
        niche_key: str | None = None,
    ) -> PromptPackage:
        topic_clean = " ".join(topic_input.strip().split()) or "AI-generated short"
        niche_label = niche_key or "general"
        title = topic_clean[:80]
        tags = [topic_clean.lower(), niche_label.lower(), "arka autopilot"]

        return PromptPackage.model_validate(
            {
                "working_title": title,
                "hook": f"Quick-hit short about {topic_clean}.",
                "visual_concept": (
                    f"Vertical AI-generated short for lane {lane} with bold captions "
                    f"and a clear {niche_label} storytelling angle."
                ),
                "segment_prompts": [
                    {
                        "segment_index": 1,
                        "duration_seconds": 8,
                        "prompt": PlanningService._build_fallback_segment_prompt(
                            topic=topic_clean,
                            lane=lane,
                            niche_label=niche_label,
                            beat="hook_reveal",
                        ),
                    },
                    {
                        "segment_index": 2,
                        "duration_seconds": 10,
                        "prompt": PlanningService._build_fallback_segment_prompt(
                            topic=topic_clean,
                            lane=lane,
                            niche_label=niche_label,
                            beat="core_explanation",
                        ),
                    },
                    {
                        "segment_index": 3,
                        "duration_seconds": 8,
                        "prompt": PlanningService._build_fallback_segment_prompt(
                            topic=topic_clean,
                            lane=lane,
                            niche_label=niche_label,
                            beat="payoff",
                        ),
                    },
                ],
                "provider_preferences": ["flow"],
                "duration_target_seconds": 30,
                "caption_intent": "Fast, clear, and easy to subtitle.",
                "youtube_title": title[:100],
                "youtube_description": (
                    f"Autopilot-generated short about {topic_clean} for the {niche_label} lane."
                ),
                "youtube_tags": tags,
                "review_focus_points": [
                    "hook clarity",
                    "visual coherence",
                    "caption readability",
                ],
            }
        )

    @staticmethod
    def _normalize_prompt_package(package: PromptPackage, *, lane: str) -> PromptPackage:
        if lane == "generated_short_youtube":
            return package.model_copy(update={"provider_preferences": ["flow"]})
        return package

    @staticmethod
    def _build_fallback_segment_prompt(
        *,
        topic: str,
        lane: str,
        niche_label: str,
        beat: str,
    ) -> str:
        if beat == "hook_reveal":
            return (
                f"Camera: tight macro-to-medium reveal with a slow push-in. "
                f"Subject: the most visually striking version of {topic}. "
                f"Action: reveal the dramatic before-state in one clear beat that instantly hooks the viewer. "
                f"Context: a vertical short-video scene for lane {lane} inside a believable {niche_label} environment. "
                f"Style & ambiance: tactile realism, strong contrast, crisp texture detail, subtle workshop atmosphere, optional light metallic scrape audio cue."
            )
        if beat == "core_explanation":
            return (
                f"Camera: medium shot with one steady tracking move that follows the process. "
                f"Subject: the key transformation step for {topic}. "
                f"Action: show the main process or explanation clearly in one continuous action beat with readable cause and effect. "
                f"Context: same world, same object continuity, same time-of-day logic, optimized for a 9:16 short. "
                f"Style & ambiance: clear instructional storytelling, industrial detail, grounded motion, controlled pacing, subtle natural workbench audio."
            )
        return (
            f"Camera: medium-wide payoff shot with a gentle rise or orbit. "
            f"Subject: the final result of {topic}. "
            f"Action: land the transformation payoff in one memorable finishing beat that feels complete and satisfying. "
            f"Context: preserve continuity with the earlier segments and leave room for captions without crowding the frame. "
            f"Style & ambiance: premium short-form finish, polished highlight reflections, confident ending energy, restrained ambient audio."
        )
