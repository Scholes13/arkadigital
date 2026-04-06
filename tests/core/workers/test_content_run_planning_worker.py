import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.db.base import Base


@pytest.mark.asyncio
async def test_plan_content_run_persists_prompt_package_and_advances_stage(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run
    from core.pipeline.contracts import PromptPackage, PromptSegment
    from core.workers.analytics_worker import _plan_content_run_async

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
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    dispatched: list[tuple[str, int]] = []

    async def fake_enqueue(stage: str, run_id: int):
        dispatched.append((stage, run_id))

    async def fake_build_prompt_package(self, *, topic_input: str, lane: str, niche_key=None):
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
            provider_preferences=["veo"],
            duration_target_seconds=30,
            caption_intent="Educational and urgent.",
            youtube_title="Roman Empire Facts in 30 Seconds",
            youtube_description="Quick history short.",
            youtube_tags=["roman empire", "history"],
            review_focus_points=["caption readability"],
        )

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("core.workers.content_run_dispatch.enqueue_content_run_stage", fake_enqueue)
    monkeypatch.setattr(
        "core.pipeline.planning_service.PlanningService.build_prompt_package",
        fake_build_prompt_package,
    )

    result = await _plan_content_run_async(run_id)

    assert result["status"] == "queued_for_generation"
    assert result["current_stage"] == "queued_for_generation"
    assert result["prompt_package"]["youtube_title"] == "Roman Empire Facts in 30 Seconds"
    assert dispatched == [("queued_for_generation", run_id)]

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "queued_for_generation"
        assert refreshed.prompt_package_json["youtube_title"] == "Roman Empire Facts in 30 Seconds"

    await engine.dispose()


@pytest.mark.asyncio
async def test_plan_content_run_fails_when_enqueue_to_generation_fails(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run
    from core.workers.analytics_worker import _plan_content_run_async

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
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    async def fake_enqueue(stage: str, run_id: int):
        return False

    async def fake_build_prompt_package(self, *, topic_input: str, lane: str, niche_key=None):
        from core.pipeline.contracts import PromptPackage, PromptSegment

        return PromptPackage(
            working_title="Roman Empire Facts",
            hook="Rome moved fast.",
            visual_concept="Cinematic history short.",
            segment_prompts=[PromptSegment(segment_index=1, duration_seconds=10, prompt="Ancient Rome city flythrough.")],
            provider_preferences=["veo"],
            duration_target_seconds=30,
            caption_intent="Educational and urgent.",
            youtube_title="Roman Empire Facts in 30 Seconds",
            youtube_description="Quick history short.",
            youtube_tags=["roman empire", "history"],
            review_focus_points=["caption readability"],
        )

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("core.workers.content_run_dispatch.enqueue_content_run_stage", fake_enqueue)
    monkeypatch.setattr(
        "core.pipeline.planning_service.PlanningService.build_prompt_package",
        fake_build_prompt_package,
    )

    result = await _plan_content_run_async(run_id)

    assert result["status"] == "failed"
    assert "enqueue" in result["error"].lower()

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "failed"

    await engine.dispose()
