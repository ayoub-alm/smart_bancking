"""Uniform RFC 7807 errors with stable machine codes and field errors the UI can act on."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.domain.transitions import TransitionError


class DomainError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        errors: list[dict[str, str]] | None = None,
        extra: dict[str, Any] | None = None,
    ):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.errors = errors or []
        self.extra = extra or {}


def not_found(what: str = "Demande") -> DomainError:
    # Same answer for "does not exist" and "not yours": never leak other clients' data.
    return DomainError(404, "NOT_FOUND", f"{what} introuvable.")


def stale_version(current: int) -> DomainError:
    return DomainError(
        409,
        "STALE_VERSION",
        "La demande a été modifiée entre-temps. Rechargez-la avant d'agir.",
        extra={"current_lock_version": current},
    )


def problem(status: int, code: str, message: str, errors=None, extra=None) -> JSONResponse:
    body = {"type": f"urn:bank:error:{code.lower()}", "title": code, "status": status, "code": code, "detail": message}
    if errors:
        body["errors"] = errors
    if extra:
        body.update(extra)
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(_: Request, exc: DomainError):
        return problem(exc.status_code, exc.code, exc.message, exc.errors, exc.extra)

    @app.exception_handler(TransitionError)
    async def _transition(_: Request, exc: TransitionError):
        return problem(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        errors = [
            {"field": ".".join(str(p) for p in e["loc"][1:]) or "body", "code": e["type"].upper(), "message": e["msg"]}
            for e in exc.errors()
        ]
        return problem(422, "VALIDATION_ERROR", "Données invalides.", errors)
