import pytest

from core.pipeline.contracts import PromptPackage, PromptSegment


def _build_package(**overrides) -> PromptPackage:
    payload = {
        "working_title": "Roman Empire Facts",
        "hook": "Rome moved faster than you think.",
        "visual_concept": "Cinematic history short with bold captions.",
        "segment_prompts": [
            {
                "segment_index": 1,
                "duration_seconds": 10,
                "prompt": "Ancient Rome city skyline at sunrise with dramatic motion.",
            }
        ],
        "provider_preferences": ["veo"],
        "duration_target_seconds": 30,
        "caption_intent": "Educational and punchy.",
        "youtube_title": "Roman Empire Facts in 30 Seconds",
        "youtube_description": "Quick history short with surprising Roman empire facts.",
        "youtube_tags": ["roman empire", "history shorts"],
        "review_focus_points": ["caption readability", "visual clarity"],
    }
    payload.update(overrides)
    return PromptPackage.model_validate(payload)


@pytest.mark.asyncio
async def test_review_service_approves_publishable_run():
    from core.pipeline.review_service import ReviewService

    async def fake_probe(video_asset_uri: str):
        return {
            "readable": True,
            "frame_count": 180,
            "width": 1080,
            "height": 1920,
            "face_count": 1,
        }

    service = ReviewService(video_probe_fn=fake_probe)
    report = await service.review_run(
        prompt_package=_build_package(),
        video_asset_uri="I:/tmp/fake.mp4",
        transcript_text="Three fast Roman empire facts with readable subtitles.",
        revision_count=0,
        max_revisions=2,
    )

    assert report.recommendation == "approve_for_upload"
    assert report.quality_score >= 0.8
    assert report.failure_reasons == []


@pytest.mark.asyncio
async def test_review_service_requests_metadata_revision_when_tags_missing():
    from core.pipeline.review_service import ReviewService

    async def fake_probe(video_asset_uri: str):
        return {
            "readable": True,
            "frame_count": 180,
            "width": 1080,
            "height": 1920,
            "face_count": 1,
        }

    service = ReviewService(video_probe_fn=fake_probe)
    report = await service.review_run(
        prompt_package=_build_package(youtube_tags=[]),
        video_asset_uri="I:/tmp/fake.mp4",
        transcript_text="Three fast Roman empire facts with readable subtitles.",
        revision_count=0,
        max_revisions=2,
    )

    assert report.recommendation == "revise_metadata"
    assert "youtube_tags" in report.metadata_changes


@pytest.mark.asyncio
async def test_review_service_requests_regeneration_for_unusable_video():
    from core.pipeline.review_service import ReviewService

    async def fake_probe(video_asset_uri: str):
        return {
            "readable": False,
            "frame_count": 0,
            "width": 0,
            "height": 0,
            "face_count": 0,
        }

    service = ReviewService(video_probe_fn=fake_probe)
    report = await service.review_run(
        prompt_package=_build_package(),
        video_asset_uri="I:/tmp/fake.mp4",
        transcript_text="",
        revision_count=0,
        max_revisions=2,
    )

    assert report.recommendation == "regenerate_video"
    assert report.failure_reasons


@pytest.mark.asyncio
async def test_review_service_fails_terminal_after_revision_budget_exhausted():
    from core.pipeline.review_service import ReviewService

    async def fake_probe(video_asset_uri: str):
        return {
            "readable": False,
            "frame_count": 0,
            "width": 0,
            "height": 0,
            "face_count": 0,
        }

    service = ReviewService(video_probe_fn=fake_probe)
    report = await service.review_run(
        prompt_package=_build_package(),
        video_asset_uri="I:/tmp/fake.mp4",
        transcript_text="",
        revision_count=2,
        max_revisions=2,
    )

    assert report.recommendation == "fail_terminal"
    assert "revision budget exhausted" in " ".join(report.failure_reasons).lower()
