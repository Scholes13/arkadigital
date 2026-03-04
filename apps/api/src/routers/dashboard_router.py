from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.src.models.account import Account
from apps.api.src.models.job import Job
from apps.api.src.models.niche import Niche
from apps.api.src.models.post_metric import PostMetric
from apps.api.src.models.trending import Trending
from apps.api.src.models.videogen_account import VideoGenAccount
from shared.db.session import get_db

router = APIRouter()


@router.get("/stats")
async def get_dashboard_stats(db: AsyncSession = Depends(get_db)):
    """Aggregated dashboard statistics."""
    accounts = (await db.execute(select(func.count(Account.id)))).scalar() or 0
    active_jobs = (await db.execute(
        select(func.count(Job.id)).where(Job.status.in_(["pending", "processing"]))
    )).scalar() or 0
    total_jobs = (await db.execute(select(func.count(Job.id)))).scalar() or 0
    niches = (await db.execute(select(func.count(Niche.id)))).scalar() or 0
    total_views = (await db.execute(select(func.coalesce(func.sum(PostMetric.views), 0)))).scalar() or 0
    trending_count = (await db.execute(select(func.count(Trending.id)))).scalar() or 0
    videogen_accounts = (await db.execute(select(func.count(VideoGenAccount.id)))).scalar() or 0

    return {
        "accounts": accounts,
        "active_jobs": active_jobs,
        "total_jobs": total_jobs,
        "niches": niches,
        "total_views": total_views,
        "trending_count": trending_count,
        "videogen_accounts": videogen_accounts,
    }
