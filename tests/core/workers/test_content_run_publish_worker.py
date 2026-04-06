import json

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.db.base import Base
from shared.encryption import encrypt_credentials


@pytest.mark.asyncio
async def test_upload_content_run_persists_publish_result_and_marks_published(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.account import Account
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.contracts import PromptPackage, PromptSegment, ReviewReport
    from core.pipeline.state_machine import RunStatus
    from core.workers.publish_worker import _upload_content_run_to_youtube_async

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    key = "test-key-32-chars-long-enough!!"
    oauth_payload = {
        "token": "access-token",
        "refresh_token": "refresh-token",
        "token_uri": "https://oauth2.googleapis.com/token",
        "client_id": "client-id",
        "client_secret": "client-secret",
        "scopes": ["https://www.googleapis.com/auth/youtube.upload"],
    }

    async with session_factory() as session:
        account = Account(
            platform="youtube",
            username="@arka",
            credentials_encrypted=encrypt_credentials(json.dumps(oauth_payload), key),
            status="active",
        )
        session.add(account)
        await session.commit()
        await session.refresh(account)

        run = await create_run(
            session,
            lane="generated_short_youtube",
            topic_input="Roman empire fact short",
            niche_key="history",
            account_id=account.id,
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
            provider_preferences=["wan_2.6"],
            duration_target_seconds=30,
            caption_intent="Educational and urgent.",
            youtube_title="Roman Empire Facts in 30 Seconds",
            youtube_description="Quick history short.",
            youtube_tags=["roman empire", "history"],
            review_focus_points=["caption readability"],
        ).model_dump(mode="json")
        run.review_report_json = ReviewReport(
            quality_score=0.9,
            recommendation="approve_for_upload",
            failure_reasons=[],
            prompt_changes=[],
            metadata_changes={},
        ).model_dump(mode="json")
        run.video_asset_uri = "I:/tmp/final.mp4"
        run.thumbnail_asset_uri = "I:/tmp/thumb.png"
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

    async def fake_default_publish(task):
        return {
            "post_id": "yt-123",
            "url": "https://www.youtube.com/watch?v=yt-123",
        }

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("shared.config.settings.CREDENTIAL_ENCRYPTION_KEY", key)
    monkeypatch.setattr(
        "core.workers.publish_worker._default_publish_task",
        fake_default_publish,
    )

    result = await _upload_content_run_to_youtube_async(run_id)

    assert result["status"] == "published"
    assert result["publish_video_id"] == "yt-123"

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "published"
        assert refreshed.publish_video_id == "yt-123"
        assert refreshed.publish_url.endswith("yt-123")

    await engine.dispose()


@pytest.mark.asyncio
async def test_upload_content_run_is_idempotent_after_publish(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.contracts import PromptPackage, PromptSegment, ReviewReport
    from core.pipeline.state_machine import RunStatus
    from core.workers.publish_worker import _upload_content_run_to_youtube_async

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
            provider_preferences=["wan_2.6"],
            duration_target_seconds=30,
            caption_intent="Educational and urgent.",
            youtube_title="Roman Empire Facts in 30 Seconds",
            youtube_description="Quick history short.",
            youtube_tags=["roman empire", "history"],
            review_focus_points=["caption readability"],
        ).model_dump(mode="json")
        run.review_report_json = ReviewReport(
            quality_score=0.9,
            recommendation="approve_for_upload",
            failure_reasons=[],
            prompt_changes=[],
            metadata_changes={},
        ).model_dump(mode="json")
        run.video_asset_uri = "I:/tmp/final.mp4"
        run.publish_status = "published"
        run.publish_video_id = "yt-123"
        run.publish_url = "https://www.youtube.com/watch?v=yt-123"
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
        run = await transition_run(session, run, RunStatus.UPLOADING)
        run = await transition_run(session, run, RunStatus.PUBLISHED)
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    async def should_not_run(*args, **kwargs):
        raise AssertionError("execute_publish_task should not run for duplicate upload delivery")

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("core.workers.publish_worker.execute_publish_task", should_not_run)

    result = await _upload_content_run_to_youtube_async(run_id)

    assert result["status"] == "published"
    assert result["publish_video_id"] == "yt-123"
    assert result["noop"] is True

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "published"

    await engine.dispose()
