import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.db.base import Base


@pytest.mark.asyncio
async def test_edit_content_run_persists_thumbnail_and_advances_review_stage(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.state_machine import RunStatus
    from core.workers.videogen_worker import _edit_content_run_video_async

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
        run.video_asset_uri = "I:/tmp/generated.mp4"
        await session.commit()
        await session.refresh(run)
        run = await transition_run(session, run, RunStatus.PLANNING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_GENERATION)
        run = await transition_run(session, run, RunStatus.GENERATING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_EDIT)
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    async def fake_prepare_publish_asset(self, video_asset_uri: str, *, run_id: int | None = None):
        return type(
            "EditResult",
            (),
            {
                "output_path": "I:/tmp/final.mp4",
                "thumbnail_path": "I:/tmp/thumb.png",
                "filters_applied": ["prepare_publish_asset"],
            },
        )()

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr(
        "shared.pipeline_assets.persist_asset",
        lambda source_path, **kwargs: "I:/tmp/final.mp4"
        if source_path.endswith(".mp4")
        else "I:/tmp/thumb.png",
    )
    monkeypatch.setattr(
        "core.pipeline.edit_service.EditService.prepare_publish_asset",
        fake_prepare_publish_asset,
    )

    result = await _edit_content_run_video_async(run_id)

    assert result["status"] == "queued_for_review"
    assert result["video_asset_uri"] == "I:/tmp/final.mp4"
    assert result["thumbnail_asset_uri"] == "I:/tmp/thumb.png"

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "queued_for_review"
        assert refreshed.thumbnail_asset_uri == "I:/tmp/thumb.png"

    await engine.dispose()


@pytest.mark.asyncio
async def test_edit_content_run_passes_run_id_to_edit_service(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.state_machine import RunStatus
    from core.workers.videogen_worker import _edit_content_run_video_async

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
        run.video_asset_uri = "I:/tmp/generated/seg0.mp4"
        await session.commit()
        await session.refresh(run)
        run = await transition_run(session, run, RunStatus.PLANNING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_GENERATION)
        run = await transition_run(session, run, RunStatus.GENERATING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_EDIT)
        run_id = run.id

    captured = {}

    async def fake_publish_job_event(**kwargs):
        return 1

    async def fake_prepare_publish_asset(self, video_asset_uri: str, *, run_id: int | None = None):
        captured["video_asset_uri"] = video_asset_uri
        captured["run_id"] = run_id
        return type(
            "EditResult",
            (),
            {
                "output_path": "I:/tmp/final.mp4",
                "thumbnail_path": "I:/tmp/thumb.png",
                "filters_applied": ["prepare_publish_asset", "compose"],
            },
        )()

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr(
        "shared.pipeline_assets.persist_asset",
        lambda source_path, **kwargs: "I:/tmp/final.mp4"
        if source_path.endswith(".mp4")
        else "I:/tmp/thumb.png",
    )
    monkeypatch.setattr(
        "core.pipeline.edit_service.EditService.prepare_publish_asset",
        fake_prepare_publish_asset,
    )

    await _edit_content_run_video_async(run_id)

    assert captured == {
        "video_asset_uri": "I:/tmp/generated/seg0.mp4",
        "run_id": run_id,
    }

    await engine.dispose()


@pytest.mark.asyncio
async def test_edit_content_run_is_idempotent_after_thumbnail_exists(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.state_machine import RunStatus
    from core.workers.videogen_worker import _edit_content_run_video_async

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
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    async def should_not_run(*args, **kwargs):
        raise AssertionError("prepare_publish_asset should not run for duplicate edit delivery")

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr(
        "core.pipeline.edit_service.EditService.prepare_publish_asset",
        should_not_run,
    )

    result = await _edit_content_run_video_async(run_id)

    assert result["status"] == "queued_for_review"
    assert result["thumbnail_asset_uri"] == "I:/tmp/thumb.png"
    assert result["noop"] is True

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "queued_for_review"

    await engine.dispose()


@pytest.mark.asyncio
async def test_edit_content_run_fails_when_enqueue_to_review_fails(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.state_machine import RunStatus
    from core.workers.videogen_worker import _edit_content_run_video_async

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
        run.video_asset_uri = "I:/tmp/generated.mp4"
        await session.commit()
        await session.refresh(run)
        run = await transition_run(session, run, RunStatus.PLANNING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_GENERATION)
        run = await transition_run(session, run, RunStatus.GENERATING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_EDIT)
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    async def fake_prepare_publish_asset(self, video_asset_uri: str, *, run_id: int | None = None):
        return type(
            "EditResult",
            (),
            {
                "output_path": "I:/tmp/final.mp4",
                "thumbnail_path": "I:/tmp/thumb.png",
                "filters_applied": ["prepare_publish_asset"],
            },
        )()

    async def fake_enqueue(stage: str, run_id: int):
        return False

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("core.workers.content_run_dispatch.enqueue_content_run_stage", fake_enqueue)
    monkeypatch.setattr(
        "shared.pipeline_assets.persist_asset",
        lambda source_path, **kwargs: "I:/tmp/final.mp4"
        if source_path.endswith(".mp4")
        else "I:/tmp/thumb.png",
    )
    monkeypatch.setattr(
        "core.pipeline.edit_service.EditService.prepare_publish_asset",
        fake_prepare_publish_asset,
    )

    result = await _edit_content_run_video_async(run_id)

    assert result["status"] == "failed"
    assert "enqueue" in result["error"].lower()

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "failed"

    await engine.dispose()
