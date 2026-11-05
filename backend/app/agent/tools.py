"""Server-side tools exposed to the LLM.

Contract rules
* Tools run *as the authenticated client* (Actor built from the verified token). No tool accepts a
  user/client id; an optional account_id is only a hint, re-checked by access.get_own_account.
* The same services, rules and audit as the REST API are used: the agent has no extra power.
* There is deliberately no tool to approve, reject, activate, change rights or edit dossier status.
* propose_submission only *creates* a confirmation card; using it requires the client's click.
"""

import uuid
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.provider import ToolSpec
from app.core.errors import DomainError
from app.db.models import LimitRequest
from app.domain import rules
from app.domain.enums import Role
from app.services import access, requests as svc, views
from app.services.access import Actor
from app.services.tx import commit

TOOLS: list[ToolSpec] = [
    ToolSpec(
        "get_my_limit_status",
        "Retourne le plafond initial et actuel du client connecté, l'état de son dossier et sa demande en cours.",
        {},
    ),
    ToolSpec("get_rules", "Retourne les règles (fictives) applicables aux demandes d'augmentation temporaire de plafond.", {}),
    ToolSpec(
        "get_request_status",
        "Retourne l'état d'une demande du client connecté (par référence PLF-AAAA-NNNNNN, sinon la plus récente).",
        {"reference": {"type": "string", "description": "Référence de la demande, optionnelle"}},
    ),
    ToolSpec(
        "prepare_draft",
        "Crée ou met à jour le brouillon persistant du client (aucune soumission). Champs optionnels : "
        "seuls ceux fournis sont modifiés.",
        {
            "amount": {"type": "integer", "description": "Plafond total souhaité en DH"},
            "duration_days": {"type": "integer", "description": "Durée en jours (1 à 7)"},
            "reason": {"type": "string", "description": "Motif de la demande"},
        },
    ),
    ToolSpec(
        "propose_submission",
        "Vérifie le brouillon et prépare une carte de confirmation affichée au client. Ne soumet PAS : "
        "seul le clic du client sur « Confirmer » soumet la demande.",
        {},
    ),
]
TOOL_NAMES = {t.name for t in TOOLS}
MUTATING = {"prepare_draft", "propose_submission"}


class DraftArgs(BaseModel):
    amount: int | None = Field(default=None, ge=0, le=10_000_000)
    duration_days: int | None = Field(default=None, ge=0, le=365)
    reason: str | None = Field(default=None, max_length=500)


class StatusArgs(BaseModel):
    reference: str | None = Field(default=None, max_length=32)


@dataclass
class ToolOutcome:
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    error: dict[str, Any] | None = None
    block: dict[str, Any] | None = None  # what the UI shows for this tool call

    def for_llm(self) -> dict[str, Any]:
        return {"ok": self.ok, "data": self.data} if self.ok else {"ok": False, "error": self.error}


def _status_view(req: LimitRequest) -> dict[str, Any]:
    return {
        "id": str(req.id),
        "reference": req.reference,
        "status": req.status,
        "status_label": views.STATUS_LABELS[req.status],
        "amount": req.amount,
        "duration_days": req.duration_days,
        "reason": req.reason,
        "revision": req.revision,
        "expires_at": req.expires_at.isoformat() if req.expires_at else None,
    }


async def _latest_request(session: AsyncSession, actor: Actor, reference: str | None) -> LimitRequest | None:
    stmt = select(LimitRequest).where(LimitRequest.client_id == actor.client.id).execution_options(populate_existing=True)
    if reference:
        stmt = stmt.where(LimitRequest.reference == reference.strip().upper())
    return (await session.execute(stmt.order_by(LimitRequest.updated_at.desc()).limit(1))).scalar_one_or_none()


async def execute(session: AsyncSession, actor: Actor, name: str, raw_args: dict[str, Any]) -> ToolOutcome:
    if name not in TOOL_NAMES:
        return ToolOutcome(False, error={"code": "UNKNOWN_TOOL", "message": f"Outil inconnu : {name}"})
    if actor.client is None or not actor.has(Role.CLIENT):
        return ToolOutcome(False, error={"code": "ROLE_NOT_ALLOWED", "message": "Assistant réservé aux clients."})
    try:
        return await _dispatch(session, actor, name, raw_args or {})
    except ValidationError as exc:
        return ToolOutcome(False, error={"code": "INVALID_ARGUMENTS", "message": str(exc.errors()[0]["msg"])})
    except DomainError as exc:
        await session.rollback()
        return ToolOutcome(False, error={"code": exc.code, "message": exc.message, "errors": exc.errors})


async def _dispatch(session: AsyncSession, actor: Actor, name: str, raw: dict[str, Any]) -> ToolOutcome:
    if name == "get_rules":
        data = {**rules.RULES_SUMMARY, "notes": [
            "Le plafond demandé est un montant total, strictement supérieur au plafond initial.",
            "La durée court à partir de la confirmation d'activation par la banque.",
            "Un dossier client incomplet empêche la soumission.",
            "Une seule demande en cours ou un seul plafond temporaire actif par compte.",
        ]}
        return ToolOutcome(True, data, block={"type": "system_data", "title": "Règles applicables", "data": data})

    if name == "get_my_limit_status":
        account = await access.get_own_account(session, actor, None)
        current = await _latest_request(session, actor, None)
        data = {
            "account_number": account.number,
            "base_limit": account.base_limit,
            "current_limit": account.current_limit,
            "dossier_complete": actor.client.dossier_complete,
            "latest_request": _status_view(current) if current else None,
        }
        return ToolOutcome(True, data, block={"type": "system_data", "title": "Votre plafond", "data": data})

    if name == "get_request_status":
        args = StatusArgs.model_validate(raw)
        req = await _latest_request(session, actor, args.reference)
        data = {"request": _status_view(req) if req else None}
        return ToolOutcome(True, data, block={"type": "system_data", "title": "État de la demande", "data": data})

    if name == "prepare_draft":
        args = DraftArgs.model_validate(raw)
        draft = await svc.find_draft(session, actor)
        if draft is None:
            draft = await svc.create_draft(session, actor, None, args.amount, args.duration_days, args.reason)
            created = True
        else:
            draft, roles = await access.get_request(session, actor, draft.id, for_update=True)
            updates = {k: v for k, v in args.model_dump().items() if v is not None}
            await svc.update_fields(session, actor, draft, roles, draft.lock_version, **updates)
            created = False
        blockers = [e.as_dict() for e in await svc.submission_errors(session, actor, draft)]
        await commit(session)
        data = {"draft": _status_view(draft), "blockers": blockers}
        title = "Brouillon créé" if created else "Brouillon mis à jour"
        return ToolOutcome(True, data, block={"type": "action_done", "title": title, "data": data})

    if name == "propose_submission":
        draft = await svc.find_draft(session, actor)
        if draft is None:
            return ToolOutcome(False, error={"code": "NO_DRAFT", "message": "Aucun brouillon à soumettre."})
        draft, roles = await access.get_request(session, actor, draft.id)
        conf = await svc.prepare_confirmation(session, actor, draft, roles)
        await commit(session)
        card = {
            "confirmation_id": str(conf.id),
            "request_id": str(draft.id),
            "lock_version": draft.lock_version,
            "expires_at": conf.expires_at.isoformat(),
            "params": conf.params_json,
        }
        return ToolOutcome(
            True,
            {"confirmation_ready": True, "params": conf.params_json},  # the LLM never sees the confirmation id
            block={"type": "confirmation_required", "title": "Confirmez votre demande", "data": card},
        )

    raise AssertionError(name)


def redact_args(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """What we keep in the audit trail for a tool call: no free text from the conversation."""
    return {k: (v if isinstance(v, int) else "<texte>") for k, v in (args or {}).items()} | {"tool": name}


def new_trace_id() -> str:
    return uuid.uuid4().hex[:12]
