from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.src.models.niche import Niche
from apps.api.src.schemas.niche import NicheCreate, NicheResponse, NicheUpdate
from shared.db.session import get_db

router = APIRouter()


@router.post("", response_model=NicheResponse, status_code=201)
async def create_niche(
    payload: NicheCreate,
    db: AsyncSession = Depends(get_db),
):
    niche = Niche(
        name=payload.name,
        watchlist_channels=payload.watchlist_channels,
        keywords=payload.keywords,
        posting_schedule=payload.posting_schedule,
        settings=payload.settings,
    )
    db.add(niche)
    await db.commit()
    await db.refresh(niche)
    return niche


@router.get("", response_model=list[NicheResponse])
async def list_niches(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Niche))
    return result.scalars().all()


@router.get("/{niche_id}", response_model=NicheResponse)
async def get_niche(
    niche_id: int,
    db: AsyncSession = Depends(get_db),
):
    niche = await db.get(Niche, niche_id)
    if not niche:
        raise HTTPException(status_code=404, detail="Niche not found")
    return niche


@router.patch("/{niche_id}", response_model=NicheResponse)
async def update_niche(
    niche_id: int,
    payload: NicheUpdate,
    db: AsyncSession = Depends(get_db),
):
    niche = await db.get(Niche, niche_id)
    if not niche:
        raise HTTPException(status_code=404, detail="Niche not found")

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(niche, field, value)

    await db.commit()
    await db.refresh(niche)
    return niche


@router.delete("/{niche_id}", status_code=204)
async def delete_niche(
    niche_id: int,
    db: AsyncSession = Depends(get_db),
):
    niche = await db.get(Niche, niche_id)
    if not niche:
        raise HTTPException(status_code=404, detail="Niche not found")
    await db.delete(niche)
    await db.commit()
