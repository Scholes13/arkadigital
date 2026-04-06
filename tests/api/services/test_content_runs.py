import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.db.base import Base


@pytest.mark.asyncio
async def test_create_run_sets_revision_defaults():
    from apps.api.src import models  # noqa: F401
    from apps.api.src.services.content_runs import create_run

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        run = await create_run(
            session,
            lane="generated_short_youtube",
            topic_input="Roman empire fact short",
        )

        assert run.status == "planned"
        assert run.current_stage == "planned"
        assert run.revision_count == 0
        assert run.max_revisions == 2
        assert run.publish_target == "youtube"

    await engine.dispose()


@pytest.mark.asyncio
async def test_transition_run_rejects_invalid_transition():
    from apps.api.src import models  # noqa: F401
    from apps.api.src.services.content_runs import create_run, transition_run

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        run = await create_run(
            session,
            lane="generated_short_youtube",
            topic_input="Roman empire fact short",
        )

        with pytest.raises(ValueError, match="Invalid content run transition"):
            await transition_run(session, run, "published")

    await engine.dispose()
