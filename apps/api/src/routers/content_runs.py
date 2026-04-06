from __future__ import annotations

import logging
import os

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.src.models.account import Account
from apps.api.src.models.content_run import ContentRun
from apps.api.src.schemas.content_run import (
    ContentRunCreate,
    ContentRunResponse,
    ContentRunRetry,
)
from apps.api.src.services.content_runs import create_run
from shared.db.session import get_db

logger = logging.getLogger(__name__)

router = APIRouter()


def enqueue_plan_content_run(run_id: int) -> None:
    if os.getenv("PYTEST_CURRENT_TEST") or os.getenv("ARKA_DISABLE_TASK_QUEUE") == "1":
        return
    try:
        from core.workers.celery_app import app as celery_app

        if hasattr(celery_app, "send_task"):
            celery_app.send_task(
                "core.workers.analytics_worker.plan_content_run",
                args=[run_id],
            )
    except Exception as exc:  # pragma: no cover
        logger.warning("Failed to enqueue planning task for run %s: %s", run_id, exc)


@router.post("", response_model=ContentRunResponse, status_code=201)
async def create_content_run(
    payload: ContentRunCreate,
    db: AsyncSession = Depends(get_db),
):
    if payload.account_id is not None:
        publish_account = await db.get(Account, payload.account_id)
        if publish_account is None:
            raise HTTPException(status_code=404, detail="Publish account not found")
    run = await create_run(
        db,
        lane=payload.lane,
        topic_input=payload.topic_input,
        niche_id=payload.niche_id,
        niche_key=payload.niche_key,
        account_id=payload.account_id,
        max_revisions=payload.max_revisions,
        publish_target=payload.publish_target,
    )
    enqueue_plan_content_run(run.id)
    return run


@router.get("", response_model=list[ContentRunResponse])
async def list_content_runs(
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(ContentRun).order_by(ContentRun.id))
    return result.scalars().all()


@router.get("/{run_id}", response_model=ContentRunResponse)
async def get_content_run(
    run_id: int,
    db: AsyncSession = Depends(get_db),
):
    run = await db.get(ContentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Content run not found")
    return run


@router.post("/{run_id}/retry", response_model=ContentRunResponse)
async def retry_content_run(
    run_id: int,
    payload: ContentRunRetry,
    db: AsyncSession = Depends(get_db),
):
    run = await db.get(ContentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Content run not found")
    if run.status not in {"failed", "needs_revision", "abandoned"}:
        raise HTTPException(status_code=409, detail="Content run is not retryable")

    run.status = "planned"
    run.current_stage = "planned"
    run.error_code = None
    run.error_message = None
    if payload.reset_revision_count:
        run.revision_count = 0
    await db.commit()
    await db.refresh(run)
    enqueue_plan_content_run(run.id)
    return run
