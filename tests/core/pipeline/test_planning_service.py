import json
from pathlib import Path

import pytest

from core.agent.brain import BrainResponse


class _FakeBrain:
    def __init__(self, content: str):
        self._content = content
        self.calls: list[dict[str, object]] = []

    async def complete(self, prompt: str, task_type: str = "general", **kwargs):
        self.calls.append(
            {
                "prompt": prompt,
                "task_type": task_type,
                "kwargs": kwargs,
            }
        )
        return BrainResponse(
            content=self._content,
            model="test-model",
            task_type=task_type,
        )


class _HangingBrain:
    async def complete(self, prompt: str, task_type: str = "general", **kwargs):
        await __import__("asyncio").sleep(60)


@pytest.mark.asyncio
async def test_planning_service_returns_prompt_package():
    from core.pipeline.planning_service import PlanningService

    fake_brain = _FakeBrain(
        json.dumps(
            {
                "working_title": "3 Roman Empire Facts In 30 Seconds",
                "hook": "The Roman Empire was wilder than you think.",
                "visual_concept": "Fast cinematic history short with bold captions.",
                "segment_prompts": [
                    {
                        "segment_index": 1,
                        "duration_seconds": 8,
                        "prompt": "Ancient Roman senate chamber with dramatic torchlight.",
                    },
                    {
                        "segment_index": 2,
                        "duration_seconds": 9,
                        "prompt": "Roman roads stretching across a stylized empire map.",
                    },
                ],
                "provider_preferences": ["veo", "hailuo"],
                "duration_target_seconds": 30,
                "caption_intent": "Surprising and educational.",
                "youtube_title": "3 Roman Empire Facts You Didn't Know",
                "youtube_description": "Quick history short about surprising Roman empire facts.",
                "youtube_tags": ["roman empire", "history shorts", "ancient history"],
                "review_focus_points": ["historical tone", "caption readability"],
            }
        )
    )

    service = PlanningService(brain=fake_brain)
    package = await service.build_prompt_package(
        topic_input="Roman empire fact short",
        lane="generated_short_youtube",
        niche_key="history",
    )

    assert package.youtube_title == "3 Roman Empire Facts You Didn't Know"
    assert len(package.segment_prompts) == 2
    assert package.segment_prompts[0].duration_seconds == 8
    assert fake_brain.calls[0]["task_type"] == "content_planning"


@pytest.mark.asyncio
async def test_planning_service_rejects_malformed_brain_output():
    from core.pipeline.planning_service import PlanningService

    fake_brain = _FakeBrain(
        json.dumps(
            {
                "working_title": "Broken package",
                "hook": "Missing critical fields.",
                "youtube_title": "Broken title",
            }
        )
    )

    service = PlanningService(brain=fake_brain)

    with pytest.raises(ValueError, match="Invalid prompt package"):
        await service.build_prompt_package(
            topic_input="Roman empire fact short",
            lane="generated_short_youtube",
        )


@pytest.mark.asyncio
async def test_planning_service_falls_back_when_brain_missing():
    from core.pipeline.planning_service import PlanningService

    service = PlanningService(brain=None)
    package = await service.build_prompt_package(
        topic_input="Roman empire fact short",
        lane="generated_short_youtube",
        niche_key="history",
    )

    assert package.youtube_title
    assert package.segment_prompts
    assert package.review_focus_points
    assert package.provider_preferences == ["flow"]


@pytest.mark.asyncio
async def test_planning_service_falls_back_when_brain_times_out():
    from core.pipeline.planning_service import PlanningService

    service = PlanningService(brain=_HangingBrain(), timeout_seconds=0.01)
    package = await service.build_prompt_package(
        topic_input="Roman empire fact short",
        lane="generated_short_youtube",
        niche_key="history",
    )

    assert package.youtube_title
    assert package.segment_prompts
    assert package.review_focus_points


def test_planning_service_default_brain_disabled_without_detected_credentials(monkeypatch):
    from core.pipeline.planning_service import PlanningService

    monkeypatch.setattr("shared.config.settings.OPENAI_API_KEY", "")
    monkeypatch.setattr("shared.config.settings.ANTHROPIC_API_KEY", "")
    monkeypatch.setattr("shared.config.settings.GEMINI_API_KEY", "")
    monkeypatch.setattr(
        "core.pipeline.planning_service._oauth_llm_providers_available",
        lambda: False,
    )
    monkeypatch.setattr(
        "core.pipeline.planning_service._github_copilot_credentials_available",
        lambda: False,
    )

    service = PlanningService()

    assert service._brain is None


def test_planning_service_prompt_requires_structured_plain_text_segment_prompts():
    from core.pipeline.planning_service import PlanningService

    prompt = PlanningService._build_prompt(
        topic_input="Restorasi ragum besi",
        lane="generated_short_youtube",
    )

    assert "Return only JSON" in prompt
    assert "segment_prompts must be an array of objects" in prompt
    assert "Each segment prompt must be plain natural language" in prompt
    assert "[Cinematography] + [Subject] + [Action] + [Context] + [Style & Ambiance]" in prompt
    assert "Keep one clear camera move and one clear primary action per segment" in prompt
    assert "Describe timing or pacing only when it materially improves the shot" in prompt
    assert "Prefer concise iterative prompts over overloaded prompts" in prompt
    assert "If a negative constraint is needed, keep it short and concrete" in prompt
    assert "Do not wrap the segment prompt itself in JSON" in prompt


@pytest.mark.asyncio
async def test_planning_service_fallback_segment_prompts_follow_shot_formula():
    from core.pipeline.planning_service import PlanningService

    service = PlanningService(brain=None)
    package = await service.build_prompt_package(
        topic_input="Restorasi ragum besi berkarat",
        lane="generated_short_youtube",
        niche_key="restorasi",
    )

    assert len(package.segment_prompts) == 3
    for segment in package.segment_prompts:
        assert "Camera:" in segment.prompt
        assert "Subject:" in segment.prompt
        assert "Action:" in segment.prompt
        assert "Context:" in segment.prompt
        assert "Style & ambiance:" in segment.prompt
