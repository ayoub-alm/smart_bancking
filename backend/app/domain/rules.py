"""Fictional banking rules from the specification. Pure functions, no I/O.

All amounts are whole dirhams (DH). The requested amount is the *total* temporary limit.
"""

from dataclasses import dataclass

INITIAL_LIMIT = 10_000
MAX_LIMIT = 100_000
ADVISOR_DECISION_MAX = 30_000  # inclusive: <= 30 000 the advisor decides alone
DOCUMENT_REQUIRED_ABOVE = 50_000  # strictly above 50 000 a supporting document is mandatory
MIN_DAYS = 1
MAX_DAYS = 7
REASON_MIN_LENGTH = 5
REASON_MAX_LENGTH = 500


@dataclass(frozen=True)
class FieldError:
    field: str
    code: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"field": self.field, "code": self.code, "message": self.message}


@dataclass(frozen=True)
class SubmissionInput:
    amount: int | None
    duration_days: int | None
    reason: str | None
    has_document: bool
    dossier_complete: bool
    base_limit: int = INITIAL_LIMIT


def validate_amount(amount: int | None, base_limit: int = INITIAL_LIMIT) -> list[FieldError]:
    if amount is None:
        return [FieldError("amount", "REQUIRED", "Le plafond souhaité est obligatoire.")]
    if amount <= base_limit:
        return [
            FieldError(
                "amount",
                "AMOUNT_TOO_LOW",
                f"Le plafond demandé doit être strictement supérieur au plafond initial ({base_limit} DH).",
            )
        ]
    if amount > MAX_LIMIT:
        return [FieldError("amount", "AMOUNT_TOO_HIGH", f"Le plafond demandé ne peut pas dépasser {MAX_LIMIT} DH.")]
    return []


def validate_duration(days: int | None) -> list[FieldError]:
    if days is None:
        return [FieldError("duration_days", "REQUIRED", "La durée est obligatoire.")]
    if not MIN_DAYS <= days <= MAX_DAYS:
        return [
            FieldError("duration_days", "DURATION_OUT_OF_RANGE", f"La durée doit être comprise entre {MIN_DAYS} et {MAX_DAYS} jours.")
        ]
    return []


def validate_reason(reason: str | None) -> list[FieldError]:
    text = (reason or "").strip()
    if not text:
        return [FieldError("reason", "REQUIRED", "Le motif est obligatoire.")]
    if len(text) < REASON_MIN_LENGTH:
        return [FieldError("reason", "REASON_TOO_SHORT", f"Le motif doit contenir au moins {REASON_MIN_LENGTH} caractères.")]
    if len(text) > REASON_MAX_LENGTH:
        return [FieldError("reason", "REASON_TOO_LONG", f"Le motif ne peut pas dépasser {REASON_MAX_LENGTH} caractères.")]
    return []


def document_required(amount: int | None) -> bool:
    return amount is not None and amount > DOCUMENT_REQUIRED_ABOVE


def requires_supervisor(amount: int) -> bool:
    return amount > ADVISOR_DECISION_MAX


def validate_submission(data: SubmissionInput) -> list[FieldError]:
    """Every check run by the server before a request becomes a case to process."""
    errors: list[FieldError] = []
    if not data.dossier_complete:
        errors.append(
            FieldError(
                "dossier",
                "DOSSIER_INCOMPLETE",
                "Votre dossier client est marqué incomplet : contactez votre conseiller avant de soumettre.",
            )
        )
    errors += validate_amount(data.amount, data.base_limit)
    errors += validate_duration(data.duration_days)
    errors += validate_reason(data.reason)
    if document_required(data.amount) and not data.has_document:
        errors.append(
            FieldError(
                "document",
                "DOCUMENT_REQUIRED",
                f"Un justificatif est obligatoire au-delà de {DOCUMENT_REQUIRED_ABOVE} DH.",
            )
        )
    return errors


def validate_draft_fields(amount: int | None, duration_days: int | None, reason: str | None) -> list[FieldError]:
    """Drafts may be incomplete, but values that *are* provided must be plausible."""
    errors: list[FieldError] = []
    if amount is not None:
        errors += validate_amount(amount)
    if duration_days is not None:
        errors += validate_duration(duration_days)
    if reason is not None and len(reason) > REASON_MAX_LENGTH:
        errors += validate_reason(reason)
    return errors


RULES_SUMMARY = {
    "initial_limit": INITIAL_LIMIT,
    "max_limit": MAX_LIMIT,
    "advisor_decision_max": ADVISOR_DECISION_MAX,
    "document_required_above": DOCUMENT_REQUIRED_ABOVE,
    "min_days": MIN_DAYS,
    "max_days": MAX_DAYS,
    "currency": "DH",
}
