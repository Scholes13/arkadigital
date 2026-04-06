import json

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.db.base import Base
from shared.encryption import encrypt_credentials


@pytest.mark.asyncio
async def test_autopilot_v1_happy_path(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.account import Account
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run
    from core.pipeline.contracts import PromptPackage, PromptSegment, ReviewReport
    from core.workers.analytics_worker import (
        _plan_content_run_async,
        _review_content_run_video_async,
    )
    from core.workers.publish_worker import _upload_content_run_to_youtube_async
    from core.workers.videogen_worker import (
        _edit_content_run_video_async,
        _generate_content_run_video_async,
    )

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
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    async def fake_build_prompt_package(self, *, topic_input, lane, niche_key=None):
        return PromptPackage(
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
        )

    async def fake_execute_videogen_task(task, generate_fn=None, status_fn=None):
        return type(
            "FakeVideoGenResult",
            (),
            {
                "success": True,
                "output_path": "I:/tmp/generated.mp4",
                "model_used": "wan_2.6",
                "credits_used": 0.3,
                "error": None,
            },
        )()

    async def fake_prepare_publish_asset(self, video_asset_uri: str, *, run_id: int | None = None):
        return type(
            "FakePreparedAsset",
            (),
            {
                "output_path": "I:/tmp/final.mp4",
                "thumbnail_path": "I:/tmp/thumb.png",
                "filters_applied": ["prepare_publish_asset"],
            },
        )()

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
            quality_score=0.92,
            recommendation="approve_for_upload",
            failure_reasons=[],
            prompt_changes=[],
            metadata_changes={},
        )

    async def fake_default_publish(task):
        return {
            "post_id": "yt-123",
            "url": "https://www.youtube.com/watch?v=yt-123",
        }

    async def fake_enqueue(stage: str, enqueued_run_id: int):
        return None

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("shared.config.settings.CREDENTIAL_ENCRYPTION_KEY", key)
    monkeypatch.setattr(
        "core.pipeline.planning_service.PlanningService.build_prompt_package",
        fake_build_prompt_package,
    )
    monkeypatch.setattr(
        "core.workers.videogen_worker.execute_videogen_task",
        fake_execute_videogen_task,
    )
    monkeypatch.setattr(
        "core.pipeline.edit_service.EditService.prepare_publish_asset",
        fake_prepare_publish_asset,
    )
    monkeypatch.setattr(
        "core.pipeline.review_service.ReviewService.review_run",
        fake_review_run,
    )
    monkeypatch.setattr(
        "core.workers.publish_worker._default_publish_task",
        fake_default_publish,
    )
    monkeypatch.setattr(
        "core.workers.content_run_dispatch.enqueue_content_run_stage",
        fake_enqueue,
    )
    monkeypatch.setattr(
        "shared.pipeline_assets.persist_asset",
        lambda source_path, **kwargs: source_path,
    )

    await _plan_content_run_async(run_id)
    await _generate_content_run_video_async(run_id)
    await _edit_content_run_video_async(run_id)
    await _review_content_run_video_async(run_id)
    result = await _upload_content_run_to_youtube_async(run_id)

    assert result["status"] == "published"
    assert result["publish_video_id"] == "yt-123"

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "published"
        assert refreshed.publish_url.endswith("yt-123")

    await engine.dispose()


@pytest.mark.asyncio
async def test_autopilot_v1_happy_path_autochains_from_planning(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.account import Account
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run
    from core.pipeline.contracts import PromptPackage, PromptSegment, ReviewReport
    from core.workers.analytics_worker import (
        _plan_content_run_async,
        _review_content_run_video_async,
    )
    from core.workers.publish_worker import _upload_content_run_to_youtube_async
    from core.workers.videogen_worker import (
        _edit_content_run_video_async,
        _generate_content_run_video_async,
    )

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
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    async def fake_build_prompt_package(self, *, topic_input, lane, niche_key=None):
        return PromptPackage(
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
        )

    async def fake_execute_videogen_task(task, generate_fn=None, status_fn=None):
        return type(
            "FakeVideoGenResult",
            (),
            {
                "success": True,
                "output_path": "I:/tmp/generated.mp4",
                "model_used": "wan_2.6",
                "credits_used": 0.3,
                "error": None,
            },
        )()

    async def fake_prepare_publish_asset(self, video_asset_uri: str, *, run_id: int | None = None):
        return type(
            "FakePreparedAsset",
            (),
            {
                "output_path": "I:/tmp/final.mp4",
                "thumbnail_path": "I:/tmp/thumb.png",
                "filters_applied": ["prepare_publish_asset"],
            },
        )()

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
            quality_score=0.92,
            recommendation="approve_for_upload",
            failure_reasons=[],
            prompt_changes=[],
            metadata_changes={},
        )

    async def fake_default_publish(task):
        return {
            "post_id": "yt-123",
            "url": "https://www.youtube.com/watch?v=yt-123",
        }

    async def fake_enqueue(stage: str, enqueued_run_id: int):
        if stage == "queued_for_generation":
            await _generate_content_run_video_async(enqueued_run_id)
        elif stage == "queued_for_review":
            await _review_content_run_video_async(enqueued_run_id)
        elif stage == "queued_for_edit":
            await _edit_content_run_video_async(enqueued_run_id)
        elif stage == "queued_for_upload":
            await _upload_content_run_to_youtube_async(enqueued_run_id)
        return True

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("shared.config.settings.CREDENTIAL_ENCRYPTION_KEY", key)
    monkeypatch.setattr(
        "core.pipeline.planning_service.PlanningService.build_prompt_package",
        fake_build_prompt_package,
    )
    monkeypatch.setattr(
        "core.workers.videogen_worker.execute_videogen_task",
        fake_execute_videogen_task,
    )
    monkeypatch.setattr(
        "core.pipeline.edit_service.EditService.prepare_publish_asset",
        fake_prepare_publish_asset,
    )
    monkeypatch.setattr(
        "core.pipeline.review_service.ReviewService.review_run",
        fake_review_run,
    )
    monkeypatch.setattr(
        "core.workers.publish_worker._default_publish_task",
        fake_default_publish,
    )
    monkeypatch.setattr(
        "core.workers.content_run_dispatch.enqueue_content_run_stage",
        fake_enqueue,
    )
    monkeypatch.setattr(
        "shared.pipeline_assets.persist_asset",
        lambda source_path, **kwargs: source_path,
    )

    result = await _plan_content_run_async(run_id)

    assert result["status"] == "queued_for_generation"

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "published"
        assert refreshed.publish_video_id == "yt-123"

    await engine.dispose()
