from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from core.deps import get_current_user
from database import get_session
from models import Platform, SocialAccount, SocialAccountRead, User

router = APIRouter(prefix="/accounts", tags=["accounts"])

@router.get("/", response_model=list[SocialAccountRead])
async def list_accounts(
    platform: Platform | None = None,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    stmt = select(SocialAccount).where(
        SocialAccount.owner_id == current_user.id,
        SocialAccount.is_active == True,
    )
    if platform:
        stmt = stmt.where(SocialAccount.platform == platform)
    result = await session.execute(stmt)
    return result.scalars().all()

@router.delete("/{account_id}", status_code=204)
async def disconnect_account(
    account_id: int,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        select(SocialAccount).where(
            SocialAccount.id == account_id,
            SocialAccount.owner_id == current_user.id,
        )
    )
    account = result.scalars().first()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    account.is_active = False
    session.add(account)
    await session.commit()