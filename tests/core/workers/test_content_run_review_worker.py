import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.db.base import Base


@pytest.mark.asyncio
async def test_review_content_run_persists_report_and_advances_upload_stage(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.contracts import PromptPackage, PromptSegment, ReviewReport
    from core.workers.analytics_worker import _review_content_run_video_async
    from core.pipeline.state_machine import RunStatus

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        run = await create_run(
            session,
            lane="generated_short_youtube",
            topic_input="Roman empire fact short",
            niche_key="history",
        )
        run.prompt_package_json = PromptPackage(
            working_title="Roman Empire Facts",
            hook="Rome moved fast.",
            visual_concept="Cinematic history short.",
            segment_prompts=[
                PromptSegment(
                    segment_index=1,
                    duration_seconds=10,
                    prompt="Ancient Rome city flythrough.",
                )
            ],
            provider_preferences=["veo"],
            duration_target_seconds=30,
            caption_intent="Educational and urgent.",
            youtube_title="Roman Empire Facts in 30 Seconds",
            youtube_description="Quick history short.",
            youtube_tags=["roman empire", "history"],
            review_focus_points=["caption readability"],
        ).model_dump(mode="json")
        run.video_asset_uri = "I:/tmp/fake.mp4"
        run.transcript_text = "Three fast Roman empire facts with readable subtitles."
        await session.commit()
        await session.refresh(run)
        run = await transition_run(session, run, RunStatus.PLANNING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_GENERATION)
        run = await transition_run(session, run, RunStatus.GENERATING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_EDIT)
        run = await transition_run(session, run, RunStatus.EDITING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_REVIEW)
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    dispatched: list[tuple[str, int]] = []

    async def fake_enqueue(stage: str, run_id: int):
        dispatched.append((stage, run_id))

    async def fake_review_run(
        self,
        *,
        prompt_package,
        video_asset_uri,
        transcript_text,
        revision_count,
        max_revisions,
    ):
        return ReviewReport(
            quality_score=0.91,
            recommendation="approve_for_upload",
            failure_reasons=[],
            prompt_changes=[],
            metadata_changes={},
        )

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("core.workers.content_run_dispatch.enqueue_content_run_stage", fake_enqueue)
    monkeypatch.setattr(
        "core.pipeline.review_service.ReviewService.review_run",
        fake_review_run,
    )

    result = await _review_content_run_video_async(run_id)

    assert result["status"] == "queued_for_upload"
    assert result["review_report"]["recommendation"] == "approve_for_upload"
    assert dispatched == [("queued_for_upload", run_id)]

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "queued_for_upload"
        assert refreshed.review_report_json["recommendation"] == "approve_for_upload"

    await engine.dispose()


@pytest.mark.asyncio
async def test_review_content_run_uses_composed_final_asset(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.contracts import PromptPackage, PromptSegment, ReviewReport
    from core.pipeline.state_machine import RunStatus
    from core.workers.analytics_worker import _review_content_run_video_async

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        run = await create_run(
            session,
            lane="generated_short_youtube",
            topic_input="Restorasi ragum besi berkarat",
            niche_key="restorasi",
        )
        run.prompt_package_json = PromptPackage(
            working_title="Restorasi Ragum",
            hook="Alat tua jadi seperti baru.",
            visual_concept="Macro restoration short.",
            segment_prompts=[
                PromptSegment(segment_index=1, duration_seconds=8, prompt="Ragum berkarat di meja kerja.")
            ],
            provider_preferences=["flow"],
            duration_target_seconds=8,
            caption_intent="Satisfying restoration pacing.",
            youtube_title="Restorasi Ragum Berkarat",
            youtube_description="Transformasi ragum besi lama dengan hasil final.",
            youtube_tags=["restorasi", "ragum"],
            review_focus_points=["visual continuity"],
        ).model_dump(mode="json")
        run.video_asset_uri = "I:/tmp/edited/final.mp4"
        run.thumbnail_asset_uri = "I:/tmp/edited/thumbnail.png"
        await session.commit()
        await session.refresh(run)
        run = await transition_run(session, run, RunStatus.PLANNING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_GENERATION)
        run = await transition_run(session, run, RunStatus.GENERATING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_EDIT)
        run = await transition_run(session, run, RunStatus.EDITING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_REVIEW)
        run_id = run.id

    captured = {}

    async def fake_publish_job_event(**kwargs):
        return 1

    async def fake_enqueue(stage: str, run_id: int):
        return True

    async def fake_review_run(
        self,
        *,
        prompt_package,
        video_asset_uri,
        transcript_text,
        revision_count,
        max_revisions,
    ):
        captured["video_asset_uri"] = video_asset_uri
        return ReviewReport(
            quality_score=0.9,
            recommendation="approve_for_upload",
            failure_reasons=[],
            prompt_changes=[],
            metadata_changes={},
        )

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("core.workers.content_run_dispatch.enqueue_content_run_stage", fake_enqueue)
    monkeypatch.setattr("core.pipeline.review_service.ReviewService.review_run", fake_review_run)

    await _review_content_run_video_async(run_id)

    assert captured["video_asset_uri"] == "I:/tmp/edited/final.mp4"

    await engine.dispose()


@pytest.mark.asyncio
async def test_review_content_run_regenerate_requeues_generation(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.contracts import PromptPackage, PromptSegment, ReviewReport
    from core.workers.analytics_worker import _review_content_run_video_async
    from core.pipeline.state_machine import RunStatus

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        run = await create_run(
            session,
            lane="generated_short_youtube",
            topic_input="Roman empire fact short",
            niche_key="history",
        )
        run.prompt_package_json = PromptPackage(
            working_title="Roman Empire Facts",
            hook="Rome moved fast.",
            visual_concept="Cinematic history short.",
            segment_prompts=[
                PromptSegment(
                    segment_index=1,
                    duration_seconds=10,
                    prompt="Ancient Rome city flythrough.",
                )
            ],
            provider_preferences=["veo"],
            duration_target_seconds=30,
            caption_intent="Educational and urgent.",
            youtube_title="Roman Empire Facts in 30 Seconds",
            youtube_description="Quick history short.",
            youtube_tags=["roman empire", "history"],
            review_focus_points=["caption readability"],
        ).model_dump(mode="json")
        run.video_asset_uri = "I:/tmp/fake.mp4"
        await session.commit()
        await session.refresh(run)
        run = await transition_run(session, run, RunStatus.PLANNING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_GENERATION)
        run = await transition_run(session, run, RunStatus.GENERATING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_EDIT)
        run = await transition_run(session, run, RunStatus.EDITING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_REVIEW)
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    dispatched: list[tuple[str, int]] = []

    async def fake_enqueue(stage: str, run_id: int):
        dispatched.append((stage, run_id))

    async def fake_review_run(
        self,
        *,
        prompt_package,
        video_asset_uri,
        transcript_text,
        revision_count,
        max_revisions,
    ):
        return ReviewReport(
            quality_score=0.25,
            recommendation="regenerate_video",
            failure_reasons=["visual incoherence"],
            prompt_changes=["strengthen scene continuity"],
            metadata_changes={},
        )

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("core.workers.content_run_dispatch.enqueue_content_run_stage", fake_enqueue)
    monkeypatch.setattr(
        "core.pipeline.review_service.ReviewService.review_run",
        fake_review_run,
    )

    result = await _review_content_run_video_async(run_id)

    assert result["status"] == "queued_for_generation"
    assert result["review_report"]["recommendation"] == "regenerate_video"
    assert dispatched == [("queued_for_generation", run_id)]

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "queued_for_generation"
        assert refreshed.revision_count == 1

    await engine.dispose()


@pytest.mark.asyncio
async def test_review_content_run_is_idempotent_after_report_exists(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.contracts import PromptPackage, PromptSegment, ReviewReport
    from core.pipeline.state_machine import RunStatus
    from core.workers.analytics_worker import _review_content_run_video_async

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        run = await create_run(
            session,
            lane="generated_short_youtube",
            topic_input="Roman empire fact short",
            niche_key="history",
        )
        run.prompt_package_json = PromptPackage(
            working_title="Roman Empire Facts",
            hook="Rome moved fast.",
            visual_concept="Cinematic history short.",
            segment_prompts=[
                PromptSegment(segment_index=1, duration_seconds=10, prompt="Ancient Rome city flythrough.")
            ],
            provider_preferences=["veo"],
            duration_target_seconds=30,
            caption_intent="Educational and urgent.",
            youtube_title="Roman Empire Facts in 30 Seconds",
            youtube_description="Quick history short.",
            youtube_tags=["roman empire", "history"],
            review_focus_points=["caption readability"],
        ).model_dump(mode="json")
        run.video_asset_uri = "I:/tmp/fake.mp4"
        run.review_report_json = ReviewReport(
            quality_score=0.91,
            recommendation="approve_for_upload",
            failure_reasons=[],
            prompt_changes=[],
            metadata_changes={},
        ).model_dump(mode="json")
        await session.commit()
        await session.refresh(run)
        run = await transition_run(session, run, RunStatus.PLANNING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_GENERATION)
        run = await transition_run(session, run, RunStatus.GENERATING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_EDIT)
        run = await transition_run(session, run, RunStatus.EDITING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_REVIEW)
        run = await transition_run(session, run, RunStatus.REVIEWING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_UPLOAD)
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    async def should_not_run(*args, **kwargs):
        raise AssertionError("review_run should not run for duplicate review delivery")

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr(
        "core.pipeline.review_service.ReviewService.review_run",
        should_not_run,
    )

    result = await _review_content_run_video_async(run_id)

    assert result["status"] == "queued_for_upload"
    assert result["review_report"]["recommendation"] == "approve_for_upload"
    assert result["noop"] is True

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "queued_for_upload"

    await engine.dispose()


@pytest.mark.asyncio
async def test_review_content_run_fails_when_enqueue_to_upload_fails(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.contracts import PromptPackage, PromptSegment, ReviewReport
    from core.pipeline.state_machine import RunStatus
    from core.workers.analytics_worker import _review_content_run_video_async

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        run = await create_run(
            session,
            lane="generated_short_youtube",
            topic_input="Roman empire fact short",
            niche_key="history",
        )
        run.prompt_package_json = PromptPackage(
            working_title="Roman Empire Facts",
            hook="Rome moved fast.",
            visual_concept="Cinematic history short.",
            segment_prompts=[
                PromptSegment(segment_index=1, duration_seconds=10, prompt="Ancient Rome city flythrough.")
            ],
            provider_preferences=["veo"],
            duration_target_seconds=30,
            caption_intent="Educational and urgent.",
            youtube_title="Roman Empire Facts in 30 Seconds",
            youtube_description="Quick history short.",
            youtube_tags=["roman empire", "history"],
            review_focus_points=["caption readability"],
        ).model_dump(mode="json")
        run.video_asset_uri = "I:/tmp/fake.mp4"
        run.transcript_text = "Three fast Roman empire facts with readable subtitles."
        await session.commit()
        await session.refresh(run)
        run = await transition_run(session, run, RunStatus.PLANNING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_GENERATION)
        run = await transition_run(session, run, RunStatus.GENERATING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_EDIT)
        run = await transition_run(session, run, RunStatus.EDITING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_REVIEW)
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    async def fake_enqueue(stage: str, run_id: int):
        return False

    async def fake_review_run(
        self,
        *,
        prompt_package,
        video_asset_uri,
        transcript_text,
        revision_count,
        max_revisions,
    ):
        return ReviewReport(
            quality_score=0.91,
            recommendation="approve_for_upload",
            failure_reasons=[],
            prompt_changes=[],
            metadata_changes={},
        )

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("core.workers.content_run_dispatch.enqueue_content_run_stage", fake_enqueue)
    monkeypatch.setattr(
        "core.pipeline.review_service.ReviewService.review_run",
        fake_review_run,
    )

    result = await _review_content_run_video_async(run_id)

    assert result["status"] == "failed"
    assert "enqueue" in result["error"].lower()

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "failed"

    await engine.dispose()
