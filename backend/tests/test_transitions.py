import pytest

from app.domain.enums import Action, RequestStatus as S, Role
from app.domain.transitions import GuardContext, TransitionError, allowed_actions, resolve


def ctx(amount=25_000, actor="u1", recommenders=()):
    return GuardContext(amount=amount, actor_id=actor, recommender_ids=frozenset(recommenders))


def test_normal_path():
    assert resolve(S.DRAFT, Action.SUBMIT, Role.CLIENT, ctx()) == S.SUBMITTED
    assert resolve(S.SUBMITTED, Action.APPROVE, Role.ADVISOR, ctx()) == S.APPROVED
    assert resolve(S.APPROVED, Action.ACTIVATION_SUCCEEDED, Role.SYSTEM, ctx()) == S.ACTIVE
    assert resolve(S.ACTIVE, Action.EXPIRE, Role.SYSTEM, ctx()) == S.EXPIRED


def test_complement_loop():
    assert resolve(S.SUBMITTED, Action.REQUEST_INFO, Role.ADVISOR, ctx()) == S.INFO_REQUESTED
    assert resolve(S.INFO_REQUESTED, Action.SUBMIT, Role.CLIENT, ctx()) == S.SUBMITTED


def test_no_activation_while_waiting_for_complement():
    with pytest.raises(TransitionError) as e:
        resolve(S.INFO_REQUESTED, Action.APPROVE, Role.ADVISOR, ctx())
    assert e.value.code == "INVALID_TRANSITION"


@pytest.mark.parametrize("status", [S.CANCELLED, S.REJECTED])
def test_cancelled_or_rejected_can_never_be_approved_or_activated(status):
    for action, role in [(Action.APPROVE, Role.ADVISOR), (Action.APPROVE, Role.SUPERVISOR), (Action.ACTIVATION_SUCCEEDED, Role.SYSTEM)]:
        with pytest.raises(TransitionError):
            resolve(status, action, role, ctx())


def test_advisor_cannot_decide_above_threshold():
    with pytest.raises(TransitionError) as e:
        resolve(S.SUBMITTED, Action.APPROVE, Role.ADVISOR, ctx(amount=30_001))
    assert e.value.code == "SUPERVISOR_DECISION_REQUIRED" and e.value.status_code == 403
    assert resolve(S.SUBMITTED, Action.APPROVE, Role.ADVISOR, ctx(amount=30_000)) == S.APPROVED


def test_recommendation_only_above_threshold():
    assert resolve(S.SUBMITTED, Action.RECOMMEND_APPROVE, Role.ADVISOR, ctx(amount=60_000)) == S.RECOMMENDED
    with pytest.raises(TransitionError):
        resolve(S.SUBMITTED, Action.RECOMMEND_APPROVE, Role.ADVISOR, ctx(amount=20_000))


def test_recommender_cannot_validate_as_supervisor():
    with pytest.raises(TransitionError) as e:
        resolve(S.RECOMMENDED, Action.APPROVE, Role.SUPERVISOR, ctx(amount=60_000, actor="omar", recommenders=["omar"]))
    assert e.value.code == "SEPARATION_OF_DUTIES"
    assert resolve(S.RECOMMENDED, Action.APPROVE, Role.SUPERVISOR, ctx(amount=60_000, actor="nadia", recommenders=["omar"])) == S.APPROVED


def test_cancel_only_before_first_approval_or_rejection():
    for status in (S.DRAFT, S.SUBMITTED, S.INFO_REQUESTED, S.RECOMMENDED):
        assert resolve(status, Action.CANCEL, Role.CLIENT, ctx()) == S.CANCELLED
    for status in (S.APPROVED, S.ACTIVE, S.REJECTED, S.EXPIRED):
        with pytest.raises(TransitionError):
            resolve(status, Action.CANCEL, Role.CLIENT, ctx())


def test_role_is_enforced():
    with pytest.raises(TransitionError) as e:
        resolve(S.SUBMITTED, Action.APPROVE, Role.CLIENT, ctx())
    assert e.value.code == "ROLE_NOT_ALLOWED"


def test_allowed_actions_follow_the_table():
    assert set(allowed_actions(S.SUBMITTED, {Role.ADVISOR}, ctx(amount=60_000))) == {
        Action.REQUEST_INFO, Action.RECOMMEND_APPROVE, Action.RECOMMEND_REJECT
    }
    assert set(allowed_actions(S.SUBMITTED, {Role.ADVISOR}, ctx(amount=20_000))) == {Action.REQUEST_INFO, Action.APPROVE, Action.REJECT}
    multi = allowed_actions(S.RECOMMENDED, {Role.ADVISOR, Role.SUPERVISOR}, ctx(amount=60_000, actor="omar", recommenders=["omar"]))
    assert multi == []
