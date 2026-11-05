from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import orchestrator
from app.api.deps import current_actor
from app.core.config import get_settings
from app.core.errors import DomainError
from app.db.session import get_session
from app.domain.enums import Role
from app.services.access import Actor

router = APIRouter(prefix="/agent", tags=["agent"])


@router.get("/health")
async def health():
    """Lets the UI hide the chat (and keep the forms) when the assistant is off."""
    s = get_settings()
    available = s.llm_mode == "mock" or (s.llm_mode == "gemini" and bool(s.gemini_api_key))
    return {"available": available, "provider": s.llm_mode, "model": s.gemini_model if s.llm_mode == "gemini" else None}


@router.post("/chat", response_model=orchestrator.ChatOut)
async def chat(body: orchestrator.ChatIn, actor: Actor = Depends(current_actor), session: AsyncSession = Depends(get_session)):
    if not actor.has(Role.CLIENT) or actor.client is None:
        raise DomainError(403, "ROLE_NOT_ALLOWED", "L'assistant accompagne les clients.")
    return await orchestrator.chat(session, actor, body)
