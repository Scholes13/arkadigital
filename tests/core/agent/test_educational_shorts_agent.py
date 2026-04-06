from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest


class _FakeBrainResponse:
    def __init__(self, content: str) -> None:
        self.content = content


class _FakeBrain:
    async def complete(self, prompt: str, task_type: str, **kwargs):
        package = {
            "platform": "youtube_shorts",
            "niche": "educational_facts",
            "subniche": "world-facts",
            "topic": "Bananas Are Berries",
            "hook": "Bananas are berries, but strawberries are not.",
            "fact_summary": [
                "Bananas qualify as berries botanically.",
                "Strawberries do not fit the same definition.",
                "The distinction comes from how the fruit develops.",
            ],
            "risk_notes": {"confidence": 0.9, "risk_level": "low", "safety_notes": []},
            "segments": [
                {"prompt": "Prompt 1"},
                {"prompt": "Prompt 2"},
                {"prompt": "Prompt 3"},
            ],
            "title": "Bananas Are Berries?",
            "description": "A quick botany fact for your day.",
            "hashtags": ["#facts", "#trivia", "#shorts"],
        }
        return _FakeBrainResponse(json.dumps(package))


class _FakeFactSource:
    async def fetch_source_document(self, subniche: str, topic: str | None = None):
        from core.agent.external_fact_source import SourceDocument

        return SourceDocument(
            url="https://example.test/bananas",
            title="Bananas",
            topic=topic or "Bananas Are Berries",
            source_type="test",
            raw_content="Bananas are berries. Strawberries are not.",
            clean_content="Bananas are berries. Strawberries are not.",
            language="en",
        )

    def extract_fact_cards(self, document, subniche: str):
        from core.agent.external_fact_source import FactCard

        return [
            FactCard(
                claim="Bananas are berries.",
                summary="Botanically, bananas are berries.",
                subniche=subniche,
                confidence=0.9,
                risk_level="low",
                source_refs=[document.url],
                entity_tags=["banana"],
            )
        ]

    def canonical_topic_fingerprint(self, subniche: str, topic: str, fact_cards):
        return f"{subniche}:bananas-are-berries"

    def is_duplicate_topic(self, subniche: str, topic: str, fact_cards, existing_fingerprints):
        return self.canonical_topic_fingerprint(subniche, topic, fact_cards) in existing_fingerprints


class _FakeRunResult:
    def __init__(self, final_video_path: str) -> None:
        self.project_id = "proj_test"
        self.final_video_path = final_video_path
        self.segments = []


class _FakeRunner:
    async def run(self, title: str, prompts: list[str]):
        assert len(prompts) == 3
        out = Path("outputs") / "fake_final.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"video")
        return _FakeRunResult(str(out))


class _FakePublisher:
    async def publish(self, request):
        from core.publishers.base import Platform, PublishResult, PublishStatus

        return PublishResult(
            post_id="yt_123",
            platform=Platform.YOUTUBE,
            status=PublishStatus.PUBLISHED,
            url="https://youtube.com/watch?v=yt_123",
        )


class _FakeTracker:
    def __init__(self) -> None:
        self.tracked: list[tuple[str, str, str]] = []

    def track_post(self, post_id: str, platform: str, niche_id: str = "", **kwargs):
        self.tracked.append((post_id, platform, niche_id))


@pytest.mark.asyncio
async def test_creative_prompt_requests_fast_montage_and_audio() -> None:
    from core.agent.educational_shorts_agent import EducationalShortsAgent

    source = _FakeFactSource()
    agent = EducationalShortsAgent(fact_source=source)

    doc = await source.fetch_source_document(subniche="world-facts")
    cards = source.extract_fact_cards(doc, subniche="world-facts")
    prompt = agent._creative_prompt("world-facts", doc, cards)

    assert "fast montage factual" in prompt.lower()
    assert "4-6 micro-shots" in prompt
    assert "native audio" in prompt.lower()


def test_payload_segments_are_enriched_for_fast_montage() -> None:
    from core.agent.educational_shorts_agent import EducationalShortsAgent
    from core.agent.external_fact_source import SourceDocument

    payload = {
        "topic": "Bananas Are Berries",
        "segments": [
            {"prompt": "Prompt 1"},
            {"prompt": "Prompt 2"},
            {"prompt": "Prompt 3"},
        ],
        "fact_summary": ["Bananas are berries."],
        "hashtags": ["#facts"],
    }
    document = SourceDocument(
        url="https://example.test/bananas",
        title="Bananas",
        topic="Bananas Are Berries",
        source_type="test",
        raw_content="Bananas are berries.",
        clean_content="Bananas are berries.",
        language="en",
    )

    package = EducationalShortsAgent._package_from_payload(payload, "world-facts", document)

    assert len(package.segments) == 3
    assert "4-6 micro-shots" in package.segments[0]["prompt"]
    assert "native audio" in package.segments[0]["prompt"].lower()


@pytest.mark.asyncio
async def test_educational_shorts_agent_runs_end_to_end_in_dry_run(tmp_path: Path) -> None:
    from core.agent.educational_shorts_agent import EducationalShortsAgent

    agent = EducationalShortsAgent(
        fact_source=_FakeFactSource(),
        brain=_FakeBrain(),
        short_runner=_FakeRunner(),
        publisher=_FakePublisher(),
        tracker=_FakeTracker(),
        output_dir=tmp_path,
    )

    result = await agent.run(subniche="world-facts", dry_run_publish=True)

    assert result.creative_package.topic == "Bananas Are Berries"
    assert Path(result.production.final_video_path).exists()
    assert result.publish_result is None
    assert Path(result.artifacts_dir, "creative_package.json").exists()


@pytest.mark.asyncio
async def test_educational_shorts_agent_persists_legacy_segment_keys(tmp_path: Path) -> None:
    from core.agent.educational_shorts_agent import EducationalShortsAgent
    from core.agent.flow_short_runner import ShortRunResult, ShortSegmentResult

    class _SegmentedRunner:
        async def run(self, title: str, prompts: list[str]):
            out = tmp_path / "segmented_final.mp4"
            out.write_bytes(b"video")
            return ShortRunResult(
                title=title,
                project_id="proj_segmented",
                final_video_path=str(out),
                segments=[
                    ShortSegmentResult(
                        index=0,
                        mode="t2v",
                        prompt="Prompt 1",
                        video_path=str(tmp_path / "segment_01.mp4"),
                        actual_duration_seconds=5.0,
                    )
                ],
            )

    agent = EducationalShortsAgent(
        fact_source=_FakeFactSource(),
        brain=_FakeBrain(),
        short_runner=_SegmentedRunner(),
        output_dir=tmp_path,
    )

    result = await agent.run(subniche="world-facts", dry_run_publish=True)

    production_path = Path(result.artifacts_dir, "production.json")
    payload = json.loads(production_path.read_text(encoding="utf-8"))

    assert payload["segments"][0]["output_path"].endswith("segment_01.mp4")
    assert payload["segments"][0]["duration_seconds"] == 5.0
    assert "video_path" not in payload["segments"][0]
    assert "project_id" in payload
    assert "final_video_path" in payload


@pytest.mark.asyncio
async def test_educational_shorts_agent_blocks_duplicate_topic(tmp_path: Path) -> None:
    from core.agent.educational_shorts_agent import EducationalShortsAgent, DuplicateTopicError

    history = tmp_path / "topic_history.jsonl"
    history.write_text(json.dumps({"fingerprint": "world-facts:bananas-are-berries"}) + "\n", encoding="utf-8")

    agent = EducationalShortsAgent(
        fact_source=_FakeFactSource(),
        brain=_FakeBrain(),
        short_runner=_FakeRunner(),
        output_dir=tmp_path,
        topic_history_path=history,
    )

    with pytest.raises(DuplicateTopicError):
        await agent.run(subniche="world-facts", dry_run_publish=True)


@pytest.mark.asyncio
async def test_educational_shorts_agent_tracks_published_video(tmp_path: Path) -> None:
    from core.agent.educational_shorts_agent import EducationalShortsAgent

    tracker = _FakeTracker()
    agent = EducationalShortsAgent(
        fact_source=_FakeFactSource(),
        brain=_FakeBrain(),
        short_runner=_FakeRunner(),
        publisher=_FakePublisher(),
        tracker=tracker,
        output_dir=tmp_path,
    )

    result = await agent.run(subniche="world-facts", dry_run_publish=False)

    assert result.publish_result is not None
    assert tracker.tracked == [("yt_123", "youtube", "educational_facts:world-facts")]

class _FailingBrain:
    async def complete(self, prompt: str, task_type: str, **kwargs):
        raise RuntimeError("Brain service unavailable")


class _MalformedBrain:
    async def complete(self, prompt: str, task_type: str, **kwargs):
        return _FakeBrainResponse("not valid json at all")


@pytest.mark.asyncio
async def test_brain_failure_is_logged_and_falls_back(tmp_path: Path, caplog) -> None:
    """When brain.complete raises, log the error and fall back to default package."""
    from core.agent.educational_shorts_agent import EducationalShortsAgent

    agent = EducationalShortsAgent(
        fact_source=_FakeFactSource(),
        brain=_FailingBrain(),
        short_runner=_FakeRunner(),
        output_dir=tmp_path,
    )

    with caplog.at_level(logging.WARNING):
        result = await agent.run(subniche="world-facts", dry_run_publish=True)

    # Should fall back successfully
    assert result.creative_package.topic == "Bananas Are Berries"
    assert result.creative_package.platform == "youtube_shorts"

    # Should log the brain failure
    assert any(
        "brain" in record.message.lower() and "fail" in record.message.lower()
        for record in caplog.records
    ), "Expected warning log about brain failure"


@pytest.mark.asyncio
async def test_brain_malformed_response_is_logged_and_falls_back(tmp_path: Path, caplog) -> None:
    """When brain.complete returns unparseable JSON, log the error and fall back."""
    from core.agent.educational_shorts_agent import EducationalShortsAgent

    agent = EducationalShortsAgent(
        fact_source=_FakeFactSource(),
        brain=_MalformedBrain(),
        short_runner=_FakeRunner(),
        output_dir=tmp_path,
    )

    with caplog.at_level(logging.WARNING):
        result = await agent.run(subniche="world-facts", dry_run_publish=True)

    # Should fall back successfully
    assert result.creative_package.topic == "Bananas Are Berries"

    # Should log the parsing failure
    assert any(
        "brain" in record.message.lower() and ("fail" in record.message.lower() or "error" in record.message.lower())
        for record in caplog.records
    ), "Expected warning log about brain response parsing failure"


@pytest.mark.asyncio
async def test_no_brain_does_not_log_degradation(tmp_path: Path, caplog) -> None:
    """When brain is None, no degradation warning should be logged."""
    from core.agent.educational_shorts_agent import EducationalShortsAgent

    agent = EducationalShortsAgent(
        fact_source=_FakeFactSource(),
        brain=None,
        short_runner=_FakeRunner(),
        output_dir=tmp_path,
    )

    with caplog.at_level(logging.WARNING):
        result = await agent.run(subniche="world-facts", dry_run_publish=True)

    # Should work fine with fallback
    assert result.creative_package.topic == "Bananas Are Berries"

    # Should NOT log any brain-related warnings
    assert not any(
        "brain" in record.message.lower()
        for record in caplog.records
    ), "Should not log brain warnings when brain is None"


