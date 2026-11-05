from enum import StrEnum


class Role(StrEnum):
    CLIENT = "client"
    ADVISOR = "advisor"
    SUPERVISOR = "supervisor"
    SYSTEM = "system"  # worker / bank callbacks, never a human


class RequestStatus(StrEnum):
    """Business state of a limit request (what the request *is*)."""

    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"  # waiting for the advisor
    INFO_REQUESTED = "INFO_REQUESTED"  # waiting for the client (complement loop)
    RECOMMENDED = "RECOMMENDED"  # advisor recommendation sent to the supervisor team
    APPROVED = "APPROVED"  # favourable decision, activation not yet confirmed by the bank
    ACTIVE = "ACTIVE"  # temporary limit effectively applied by the bank
    EXPIRED = "EXPIRED"  # temporary limit ended, initial limit restored
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


# Statuses that "occupy" the account: at most one per account (enforced by a partial unique index).
OPEN_STATUSES = (
    RequestStatus.SUBMITTED,
    RequestStatus.INFO_REQUESTED,
    RequestStatus.RECOMMENDED,
    RequestStatus.APPROVED,
    RequestStatus.ACTIVE,
)
TERMINAL_STATUSES = (RequestStatus.EXPIRED, RequestStatus.REJECTED, RequestStatus.CANCELLED)


class Action(StrEnum):
    """Everything that can happen to a request. Human decisions are a subset (DecisionKind)."""

    SUBMIT = "SUBMIT"
    CANCEL = "CANCEL"
    REQUEST_INFO = "REQUEST_INFO"
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    RECOMMEND_APPROVE = "RECOMMEND_APPROVE"
    RECOMMEND_REJECT = "RECOMMEND_REJECT"
    ACTIVATION_SUCCEEDED = "ACTIVATION_SUCCEEDED"
    EXPIRE = "EXPIRE"


DECISION_ACTIONS = (
    Action.REQUEST_INFO,
    Action.APPROVE,
    Action.REJECT,
    Action.RECOMMEND_APPROVE,
    Action.RECOMMEND_REJECT,
)


class AttemptOutcome(StrEnum):
    """Execution result of a call to the simulated bank (separate from the business state)."""

    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"  # bank answered with an error: nothing applied
    UNKNOWN = "UNKNOWN"  # timeout / lost response: maybe applied -> retry with the same idempotency key


class JobKind(StrEnum):
    ACTIVATE = "ACTIVATE"
    EXPIRE = "EXPIRE"


class JobStatus(StrEnum):
    PENDING = "PENDING"
    DONE = "DONE"
    DEAD = "DEAD"  # max attempts reached, needs a manual retry
