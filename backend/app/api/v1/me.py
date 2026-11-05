from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import schemas
from app.api.deps import current_actor
from app.domain.rules import RULES_SUMMARY
from app.db.session import get_session
from app.services.access import Actor, own_accounts

router = APIRouter(tags=["me"])


@router.get("/me", response_model=schemas.MeOut)
async def me(actor: Actor = Depends(current_actor), session: AsyncSession = Depends(get_session)):
    client = actor.client
    accounts = await own_accounts(session, actor)
    return schemas.MeOut(
        id=actor.id,
        username=actor.user.username,
        full_name=actor.user.full_name,
        roles=sorted(actor.roles),
        client_id=client.id if client else None,
        dossier_complete=client.dossier_complete if client else None,
        dossier_note=client.dossier_note if client else None,
        accounts=[schemas.AccountOut.model_validate(a) for a in accounts],
    )


@router.get("/rules")
async def rules():
    """Public, fictional rules (also used by the UI for live hints)."""
    return RULES_SUMMARY
