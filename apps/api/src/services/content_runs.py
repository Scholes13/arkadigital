from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.src.models.content_run import ContentRun
from core.pipeline.state_machine import RunStatus, can_transition


async def create_run(
    db: AsyncSession,
    *,
    lane: str,
    topic_input: str,
    niche_id: int | None = None,
    niche_key: str | None = None,
    account_id: int | None = None,
    max_revisions: int = 2,
    publish_target: str = "youtube",
) -> ContentRun:
    run = ContentRun(
        lane=lane,
        niche_id=niche_id,
        niche_key=niche_key,
        account_id=account_id,
        topic_input=topic_input,
        status=RunStatus.PLANNED.value,
        current_stage=RunStatus.PLANNED.value,
        revision_count=0,
        max_revisions=max_revisions,
        publish_target=publish_target,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)
    return run


async def load_run(db: AsyncSession, run_id: int) -> ContentRun | None:
    return await db.get(ContentRun, run_id)


async def transition_run(
    db: AsyncSession,
    run: ContentRun,
    next_status: RunStatus | str,
    *,
    error_code: str | None = None,
    error_message: str | None = None,
) -> ContentRun:
    target = next_status if isinstance(next_status, RunStatus) else RunStatus(next_status)
    current = RunStatus(run.status)
    if not can_transition(current, target):
        raise ValueError(
            f"Invalid content run transition: {current.value} -> {target.value}"
        )

    run.status = target.value
    run.current_stage = target.value
    run.error_code = error_code
    run.error_message = error_message
    await db.commit()
    await db.refresh(run)
    return run


async def record_failure(
    db: AsyncSession,
    run: ContentRun,
    *,
    error_code: str,
    error_message: str,
) -> ContentRun:
    run.status = RunStatus.FAILED.value
    run.current_stage = RunStatus.FAILED.value
    run.error_code = error_code
    run.error_message = error_message
    await db.commit()
    await db.refresh(run)
    return run
