from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.src.models.niche_playbook import NichePlaybook
from apps.api.src.models.post_metric import PostMetric
from apps.api.src.models.trending import Trending
from apps.api.src.schemas.analytics import (
    NichePlaybookResponse,
    PostMetricResponse,
    TrendingResponse,
)
from shared.db.session import get_db

router = APIRouter()


# --- Post Metrics ---


@router.get("/metrics", response_model=list[PostMetricResponse])
async def list_post_metrics(
    account_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(PostMetric)
    if account_id is not None:
        stmt = stmt.where(PostMetric.account_id == account_id)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/metrics/{metric_id}", response_model=PostMetricResponse)
async def get_post_metric(
    metric_id: int,
    db: AsyncSession = Depends(get_db),
):
    metric = await db.get(PostMetric, metric_id)
    if not metric:
        raise HTTPException(status_code=404, detail="Post metric not found")
    return metric


# --- Niche Playbooks ---


@router.get("/playbooks", response_model=list[NichePlaybookResponse])
async def list_playbooks(
    niche_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(NichePlaybook)
    if niche_id is not None:
        stmt = stmt.where(NichePlaybook.niche_id == niche_id)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/playbooks/{playbook_id}", response_model=NichePlaybookResponse)
async def get_playbook(
    playbook_id: int,
    db: AsyncSession = Depends(get_db),
):
    playbook = await db.get(NichePlaybook, playbook_id)
    if not playbook:
        raise HTTPException(status_code=404, detail="Playbook not found")
    return playbook


# --- Trending ---


@router.get("/trending", response_model=list[TrendingResponse])
async def list_trending(
    platform: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Trending)
    if platform is not None:
        stmt = stmt.where(Trending.platform == platform)
    result = await db.execute(stmt)
    return result.scalars().all()


@router.get("/trending/{trending_id}", response_model=TrendingResponse)
async def get_trending(
    trending_id: int,
    db: AsyncSession = Depends(get_db),
):
    trending = await db.get(Trending, trending_id)
    if not trending:
        raise HTTPException(status_code=404, detail="Trending entry not found")
    return trending
