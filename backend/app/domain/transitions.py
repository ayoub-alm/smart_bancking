"""The workflow as data: one table lists every allowed (status, action) pair.

Services never change `status` by hand; they call `resolve()` which returns the target status
or raises a TransitionError carrying a stable error code. The same table drives the
`allowed_actions` list returned to the UI, so screens cannot drift from the server.
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.domain import rules
from app.domain.enums import Action, RequestStatus as S, Role


@dataclass(frozen=True)
class GuardContext:
    amount: int | None
    actor_id: str
    recommender_ids: frozenset[str]  # everyone who issued a RECOMMEND_* on this request


Guard = Callable[[GuardContext], str | None]  # returns an error code or None


def advisor_can_decide(ctx: GuardContext) -> str | None:
    if ctx.amount is not None and rules.requires_supervisor(ctx.amount):
        return "SUPERVISOR_DECISION_REQUIRED"
    return None


def needs_supervisor(ctx: GuardContext) -> str | None:
    if ctx.amount is None or not rules.requires_supervisor(ctx.amount):
        return "RECOMMENDATION_NOT_APPLICABLE"
    return None


def not_the_recommender(ctx: GuardContext) -> str | None:
    if ctx.actor_id in ctx.recommender_ids:
        return "SEPARATION_OF_DUTIES"
    return None


@dataclass(frozen=True)
class Transition:
    role: Role
    target: S
    guards: tuple[Guard, ...] = ()


TRANSITIONS: dict[tuple[S, Action], Transition] = {
    # Client
    (S.DRAFT, Action.SUBMIT): Transition(Role.CLIENT, S.SUBMITTED),
    (S.INFO_REQUESTED, Action.SUBMIT): Transition(Role.CLIENT, S.SUBMITTED),  # resubmission, revision + 1
    (S.DRAFT, Action.CANCEL): Transition(Role.CLIENT, S.CANCELLED),
    (S.SUBMITTED, Action.CANCEL): Transition(Role.CLIENT, S.CANCELLED),
    (S.INFO_REQUESTED, Action.CANCEL): Transition(Role.CLIENT, S.CANCELLED),
    (S.RECOMMENDED, Action.CANCEL): Transition(Role.CLIENT, S.CANCELLED),  # a recommendation is not a decision
    # Advisor
    (S.SUBMITTED, Action.REQUEST_INFO): Transition(Role.ADVISOR, S.INFO_REQUESTED),
    (S.SUBMITTED, Action.APPROVE): Transition(Role.ADVISOR, S.APPROVED, (advisor_can_decide,)),
    (S.SUBMITTED, Action.REJECT): Transition(Role.ADVISOR, S.REJECTED, (advisor_can_decide,)),
    (S.SUBMITTED, Action.RECOMMEND_APPROVE): Transition(Role.ADVISOR, S.RECOMMENDED, (needs_supervisor,)),
    (S.SUBMITTED, Action.RECOMMEND_REJECT): Transition(Role.ADVISOR, S.RECOMMENDED, (needs_supervisor,)),
    # Supervisor
    (S.RECOMMENDED, Action.APPROVE): Transition(Role.SUPERVISOR, S.APPROVED, (not_the_recommender,)),
    (S.RECOMMENDED, Action.REJECT): Transition(Role.SUPERVISOR, S.REJECTED, (not_the_recommender,)),
    # System (worker)
    (S.APPROVED, Action.ACTIVATION_SUCCEEDED): Transition(Role.SYSTEM, S.ACTIVE),
    (S.ACTIVE, Action.EXPIRE): Transition(Role.SYSTEM, S.EXPIRED),
}


class TransitionError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 409):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


MESSAGES = {
    "SUPERVISOR_DECISION_REQUIRED": "Au-delà de 30 000 DH, le conseiller recommande et le superviseur décide.",
    "RECOMMENDATION_NOT_APPLICABLE": "Jusqu'à 30 000 DH, le conseiller décide directement.",
    "SEPARATION_OF_DUTIES": "La personne qui a recommandé la demande ne peut pas la valider comme superviseur.",
}


def resolve(status: S, action: Action, role: Role, ctx: GuardContext) -> S:
    """Return the next status, or raise TransitionError (409 invalid state, 403 forbidden)."""
    transition = TRANSITIONS.get((status, action))
    if transition is None:
        raise TransitionError(
            "INVALID_TRANSITION", f"L'action {action} n'est pas possible lorsque la demande est {status}.", 409
        )
    if transition.role != role:
        raise TransitionError("ROLE_NOT_ALLOWED", f"L'action {action} est réservée au rôle {transition.role}.", 403)
    for guard in transition.guards:
        code = guard(ctx)
        if code:
            raise TransitionError(code, MESSAGES[code], 403)
    return transition.target


def allowed_actions(status: S, roles: set[Role], ctx: GuardContext) -> list[Action]:
    """Actions this actor may perform now (used by the UI; the server re-checks on every call)."""
    result: list[Action] = []
    for (from_status, action), transition in TRANSITIONS.items():
        if from_status != status or transition.role not in roles or transition.role == Role.SYSTEM:
            continue
        if all(guard(ctx) is None for guard in transition.guards):
            result.append(action)
    return result
