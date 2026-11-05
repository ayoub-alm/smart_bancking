import pytest

from app.domain import rules
from app.domain.rules import SubmissionInput, validate_submission


def codes(errors):
    return {e.code for e in errors}


def ok_input(**kw) -> SubmissionInput:
    base = dict(amount=25_000, duration_days=3, reason="Achat véhicule", has_document=False, dossier_complete=True)
    return SubmissionInput(**(base | kw))


@pytest.mark.parametrize(
    "amount, expected",
    [(None, {"REQUIRED"}), (10_000, {"AMOUNT_TOO_LOW"}), (10_001, set()), (100_000, set()), (100_001, {"AMOUNT_TOO_HIGH"})],
)
def test_amount_bounds(amount, expected):
    assert codes(rules.validate_amount(amount)) == expected


@pytest.mark.parametrize("days, expected", [(0, {"DURATION_OUT_OF_RANGE"}), (1, set()), (7, set()), (8, {"DURATION_OUT_OF_RANGE"})])
def test_duration_bounds(days, expected):
    assert codes(rules.validate_duration(days)) == expected


def test_reason_mandatory():
    assert codes(validate_submission(ok_input(reason="  "))) == {"REQUIRED"}


@pytest.mark.parametrize("amount, needs_doc", [(50_000, False), (50_001, True)])
def test_document_threshold(amount, needs_doc):
    errors = validate_submission(ok_input(amount=amount))
    assert ("DOCUMENT_REQUIRED" in codes(errors)) is needs_doc
    assert validate_submission(ok_input(amount=amount, has_document=True)) == []


@pytest.mark.parametrize("amount, supervisor", [(30_000, False), (30_001, True)])
def test_supervisor_threshold(amount, supervisor):
    assert rules.requires_supervisor(amount) is supervisor


def test_incomplete_dossier_blocks_submission():
    assert "DOSSIER_INCOMPLETE" in codes(validate_submission(ok_input(dossier_complete=False)))


def test_errors_are_all_reported_at_once():
    errors = validate_submission(SubmissionInput(None, None, None, False, False))
    assert codes(errors) == {"DOSSIER_INCOMPLETE", "REQUIRED"}
    assert {e.field for e in errors} == {"dossier", "amount", "duration_days", "reason"}
