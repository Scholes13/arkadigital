import pytest
import json
from pathlib import Path
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.db.base import Base


@pytest.mark.asyncio
async def test_generate_content_run_persists_video_asset_and_advances_edit_stage(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.contracts import PromptPackage, PromptSegment
    from core.pipeline.state_machine import RunStatus
    from core.workers.videogen_worker import _generate_content_run_video_async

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
            provider_preferences=["wan_2.6"],
            duration_target_seconds=30,
            caption_intent="Educational and urgent.",
            youtube_title="Roman Empire Facts in 30 Seconds",
            youtube_description="Quick history short.",
            youtube_tags=["roman empire", "history"],
            review_focus_points=["caption readability"],
        ).model_dump(mode="json")
        await session.commit()
        await session.refresh(run)
        run = await transition_run(session, run, RunStatus.PLANNING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_GENERATION)
        run_id = run.id

    async def fake_publish_job_event(**kwargs):
        return 1

    async def fake_execute_videogen_task(task, generate_fn=None, status_fn=None):
        return type(
            "FakeResult",
            (),
            {
                "success": True,
                "output_path": "I:/tmp/generated.mp4",
                "model_used": "wan_2.6",
                "credits_used": 0.3,
                "error": None,
            },
        )()

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr(
        "shared.pipeline_assets.persist_asset",
        lambda source_path, **kwargs: "I:/tmp/generated.mp4",
    )
    monkeypatch.setattr(
        "core.workers.videogen_worker.execute_videogen_task",
        fake_execute_videogen_task,
    )

    result = await _generate_content_run_video_async(run_id)

    assert result["status"] == "queued_for_edit"
    assert result["video_asset_uri"] == "I:/tmp/generated.mp4"
    assert result["model_used"] == "wan_2.6"

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "queued_for_edit"
        assert refreshed.video_asset_uri == "I:/tmp/generated.mp4"

    await engine.dispose()


@pytest.mark.asyncio
async def test_generate_content_run_passes_all_segment_prompts_to_task_metadata(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.contracts import PromptPackage, PromptSegment
    from core.pipeline.state_machine import RunStatus
    from core.workers.videogen_worker import _generate_content_run_video_async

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
                PromptSegment(segment_index=1, duration_seconds=8, prompt="Ragum besi berkarat di meja kerja."),
                PromptSegment(segment_index=2, duration_seconds=10, prompt="Sikat kawat dan amplas membersihkan karat."),
                PromptSegment(segment_index=3, duration_seconds=12, prompt="Reveal before-after ragum yang mengilap."),
            ],
            provider_preferences=["flow"],
            duration_target_seconds=30,
            caption_intent="Satisfying restoration pacing.",
            youtube_title="Restorasi Ragum Berkarat",
            youtube_description="Transformasi ragum besi lama.",
            youtube_tags=["restorasi", "ragum"],
            review_focus_points=["visual continuity"],
        ).model_dump(mode="json")
        await session.commit()
        await session.refresh(run)
        run = await transition_run(session, run, RunStatus.PLANNING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_GENERATION)
        run_id = run.id

    captured_metadata = {}

    async def fake_publish_job_event(**kwargs):
        return 1

    async def fake_execute_videogen_task(task, generate_fn=None, status_fn=None):
        captured_metadata.update(task.metadata)
        return type(
            "FakeResult",
            (),
            {
                "success": True,
                "output_path": "I:/tmp/generated.mp4",
                "model_used": "flow",
                "credits_used": 1.2,
                "error": None,
            },
        )()

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr(
        "shared.pipeline_assets.persist_asset",
        lambda source_path, **kwargs: "I:/tmp/generated.mp4",
    )
    monkeypatch.setattr(
        "core.workers.videogen_worker.execute_videogen_task",
        fake_execute_videogen_task,
    )

    await _generate_content_run_video_async(run_id)

    assert captured_metadata["segment_prompts"] == [
        {
            "segment_index": 1,
            "duration_seconds": 8,
            "prompt": "Ragum besi berkarat di meja kerja.",
        },
        {
            "segment_index": 2,
            "duration_seconds": 10,
            "prompt": "Sikat kawat dan amplas membersihkan karat.",
        },
        {
            "segment_index": 3,
            "duration_seconds": 12,
            "prompt": "Reveal before-after ragum yang mengilap.",
        },
    ]

    await engine.dispose()


@pytest.mark.asyncio
async def test_generate_content_run_is_idempotent_after_asset_exists(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.content_run import ContentRun
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.contracts import PromptPackage, PromptSegment
    from core.pipeline.state_machine import RunStatus
    from core.workers.videogen_worker import _generate_content_run_video_async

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

    async def should_not_run(*args, **kwargs):
        raise AssertionError("execute_videogen_task should not run for duplicate delivery")

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("core.workers.videogen_worker.execute_videogen_task", should_not_run)

    result = await _generate_content_run_video_async(run_id)

    assert result["status"] == "queued_for_edit"
    assert result["video_asset_uri"] == "I:/tmp/generated.mp4"
    assert result["noop"] is True

    async with session_factory() as session:
        refreshed = await session.get(ContentRun, run_id)
        assert refreshed is not None
        assert refreshed.status == "queued_for_edit"

    await engine.dispose()


@pytest.mark.asyncio
async def test_default_generate_content_run_loads_flow_accounts_only(monkeypatch):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.models.videogen_account import VideoGenAccount
    from core.workers.videogen_worker import VideoGenTask, _default_generate_videogen_task

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        session.add_all(
            [
                VideoGenAccount(
                    provider="flow",
                    aggregator=None,
                    access_layer="playwright",
                    account_type="playwright_paid",
                    account_name="Browser Profile 1",
                    credentials_encrypted="ciphertext",
                    session_data={"cookies": [{"name": "sid", "value": "ok"}]},
                    models_available=["veo_3.1"],
                    quality_tier="standard",
                    status="active",
                ),
                VideoGenAccount(
                    provider="sora",
                    aggregator=None,
                    access_layer="playwright",
                    account_type="playwright_paid",
                    account_name="Deprecated Sora",
                    credentials_encrypted="ciphertext",
                    session_data={"cookies": [{"name": "sid", "value": "ok"}]},
                    models_available=["veo_3.1"],
                    quality_tier="standard",
                    status="active",
                ),
            ]
        )
        await session.commit()

    loaded_providers: list[str] = []

    def fake_load_database_accounts(self, rows, *, encryption_key):
        loaded_providers.extend(row.provider for row in rows)
        return 1

    chain_calls = []

    class FakeSceneChainPipeline:
        def __init__(self, router):
            self.router = router

        async def generate_chained(self, prompts, **kwargs):
            chain_calls.append({"prompts": prompts, "kwargs": kwargs})
            return type(
                "FakeChainResult",
                (),
                {
                    "errors": [],
                    "total_cost": 0.4,
                    "segments": [
                        type(
                            "FakeChainedSegment",
                            (),
                            {
                                "segment": type("FakeSegment", (), {"file_path": "I:/tmp/generated.mp4"})(),
                                "generation_result": type(
                                    "FakeGenResult",
                                    (),
                                    {"raw": {"model": "veo3.1"}},
                                )(),
                            },
                        )()
                    ],
                },
            )()

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr(
        "core.videogen.account_pool.AccountPool.load_database_accounts",
        fake_load_database_accounts,
    )
    monkeypatch.setattr("core.videogen.scene_chain.SceneChainPipeline", FakeSceneChainPipeline)

    result = await _default_generate_videogen_task(
        VideoGenTask(
            job_id="run-1",
            prompt="Restore a rusty bench vise dramatically.",
            duration=8,
            metadata={
                "segment_prompts": [
                    {
                        "segment_index": 1,
                        "duration_seconds": 8,
                        "prompt": "Rusty bench vise on a workshop table.",
                    },
                    {
                        "segment_index": 2,
                        "duration_seconds": 10,
                        "prompt": "Cleaning rust flakes and brushing metal teeth.",
                    },
                ]
            },
        )
    )

    assert loaded_providers == ["flow"]
    assert len(chain_calls) == 1
    assert chain_calls[0]["prompts"] == [
        {
            "segment_index": 1,
            "duration_seconds": 8,
            "prompt": "Rusty bench vise on a workshop table.",
        },
        {
            "segment_index": 2,
            "duration_seconds": 10,
            "prompt": "Cleaning rust flakes and brushing metal teeth.",
        },
    ]
    assert chain_calls[0]["kwargs"]["style_hint"] is None
    assert chain_calls[0]["kwargs"]["request_extra"] == {"provider_allowlist": ["flow"]}
    assert result["output_path"] == "I:/tmp/generated.mp4"
    assert result["model_used"] == "veo3.1"

    await engine.dispose()


@pytest.mark.asyncio
async def test_generate_content_run_persists_chain_manifest_and_segment_assets(monkeypatch, tmp_path):
    from apps.api.src import models  # noqa: F401
    from apps.api.src.services.content_runs import create_run, transition_run
    from core.pipeline.contracts import PromptPackage, PromptSegment
    from core.pipeline.state_machine import RunStatus
    from core.workers.videogen_worker import _generate_content_run_video_async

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
                PromptSegment(segment_index=1, duration_seconds=8, prompt="Ragum berkarat di meja kerja."),
                PromptSegment(segment_index=2, duration_seconds=10, prompt="Karat dibersihkan dan logam mulai mengilap."),
            ],
            provider_preferences=["flow"],
            duration_target_seconds=18,
            caption_intent="Satisfying restoration pacing.",
            youtube_title="Restorasi Ragum Berkarat",
            youtube_description="Transformasi ragum besi lama.",
            youtube_tags=["restorasi", "ragum"],
            review_focus_points=["visual continuity"],
        ).model_dump(mode="json")
        await session.commit()
        await session.refresh(run)
        run = await transition_run(session, run, RunStatus.PLANNING)
        run = await transition_run(session, run, RunStatus.QUEUED_FOR_GENERATION)
        run_id = run.id

    persisted_calls = []
    temp_manifest = tmp_path / "chain_manifest.json"
    temp_manifest.write_text(
        json.dumps(
            {
                "segments": [
                    {"file_path": "I:/tmp/generated_seg0.mp4", "duration_seconds": 8, "prompt": "seg0"},
                    {"file_path": "I:/tmp/generated_seg1.mp4", "duration_seconds": 10, "prompt": "seg1"},
                ]
            }
        ),
        encoding="utf-8",
    )
    captured_manifest = {}

    async def fake_publish_job_event(**kwargs):
        return 1

    async def fake_execute_videogen_task(task, generate_fn=None, status_fn=None):
        return type(
            "FakeResult",
            (),
            {
                "success": True,
                "output_path": "I:/tmp/generated_seg0.mp4",
                "model_used": "flow",
                "credits_used": 1.2,
                "error": None,
                "segment_paths": ["I:/tmp/generated_seg0.mp4", "I:/tmp/generated_seg1.mp4"],
                "manifest_path": str(temp_manifest),
            },
        )()

    def fake_persist_asset(source_path, **kwargs):
        persisted_calls.append({"source_path": source_path, **kwargs})
        if kwargs.get("filename") == "chain_manifest.json":
            captured_manifest["payload"] = json.loads(Path(source_path).read_text(encoding="utf-8"))
        name = kwargs.get("filename") or source_path.split("/")[-1].split("\\")[-1]
        return f"I:/persisted/run_{kwargs['run_id']}/{kwargs['stage']}/{name}"

    monkeypatch.setattr("shared.db.session.async_session", session_factory)
    monkeypatch.setattr("shared.job_events.publish_job_event", fake_publish_job_event)
    monkeypatch.setattr("shared.pipeline_assets.persist_asset", fake_persist_asset)
    monkeypatch.setattr(
        "core.workers.videogen_worker.execute_videogen_task",
        fake_execute_videogen_task,
    )

    result = await _generate_content_run_video_async(run_id)

    assert result["status"] == "queued_for_edit"
    assert result["video_asset_uri"] == f"I:/persisted/run_{run_id}/generated/seg0.mp4"
    assert persisted_calls[0] == {
        "source_path": "I:/tmp/generated_seg0.mp4",
        "run_id": run_id,
        "stage": "generated",
        "filename": "seg0.mp4",
    }
    assert persisted_calls[1] == {
        "source_path": "I:/tmp/generated_seg1.mp4",
        "run_id": run_id,
        "stage": "generated",
        "filename": "seg1.mp4",
    }
    assert persisted_calls[2]["run_id"] == run_id
    assert persisted_calls[2]["stage"] == "generated"
    assert persisted_calls[2]["filename"] == "chain_manifest.json"
    assert captured_manifest["payload"]["segments"][0]["file_path"] == f"I:/persisted/run_{run_id}/generated/seg0.mp4"
    assert captured_manifest["payload"]["segments"][1]["file_path"] == f"I:/persisted/run_{run_id}/generated/seg1.mp4"

    await engine.dispose()
