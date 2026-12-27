"""Only someone who may manage members is told why a borrower cannot borrow."""
import pytest

from apps.accounts.account_obligations import AccountDeletionPending
from apps.hardware_requests import lending_privacy as privacy
from apps.hardware_requests.issue_block_reasons import ISSUE_BLOCK_REASONS
from apps.hardware_requests.loan_eligibility import OverdueLoanBlock
from apps.hardware_requests.replay_failures import CATALOG
from apps.hardware_requests.replay_serializers import hide_private_failure
from apps.hardware_requests.workflow_errors import RequesterBlocked
from apps.makerspaces.community_policy import CommunityError
from apps.presence.guard import (
    MemberPresenceRequired, MembershipPaused, PresenceRequired, WaiverAcceptanceRequired,
)


PERSONAL = {"membership_required", "membership_paused", "term_lapsed", "minor_rules", "not_eligible",
            "borrower_blocked"}
# Replay codes about the borrower; every other code in the catalogue is public.
PERSONAL_REPLAY = {"membership_required", "eligibility_refused", "minor_refused", "requester_blocked",
                   "lending_rules"}


def test_every_code_is_named_public_or_personal():
    """A new reason or replay code is hidden until somebody adds it to the public list on purpose."""
    assert set(ISSUE_BLOCK_REASONS) - privacy.PUBLIC_REASONS == PERSONAL
    assert set(CATALOG) - privacy.PUBLIC_REPLAY_CODES == PERSONAL_REPLAY
    assert privacy.PUBLIC_REPLAY_CODES <= set(CATALOG)


def test_an_unknown_code_is_neutral(monkeypatch):
    monkeypatch.setattr(privacy, "may_see_rules", lambda viewer, _: viewer == "manager")
    assert privacy.shown_code("handover", 1, "added_later") == "lending_rules"
    assert privacy.shown_code(None, 1, "added_later") == "lending_rules"
    assert privacy.shown_code("manager", 1, "added_later") == "added_later"
    data = {"failure_code": "added_later", "failure_detail": "Exact."}
    hide_private_failure(data, lambda: "handover", 1)
    assert data == {"failure_code": "lending_rules", "failure_detail": privacy.neutral_sentence()}


def test_personal_reasons_are_one_neutral_code_without_the_right(monkeypatch):
    monkeypatch.setattr(privacy, "may_see_rules", lambda viewer, _: viewer == "manager")
    assert privacy.PUBLIC_REASONS <= set(ISSUE_BLOCK_REASONS)
    for reason in ISSUE_BLOCK_REASONS:
        assert privacy.reason_for("manager", 1, reason) == reason
        expected = "lending_rules" if reason in PERSONAL else reason
        assert privacy.reason_for("handover", 1, reason) == expected
    for acted_on in ("waiver_missing", "not_checked_in", "deposit_due", "item_archived"):
        assert privacy.reason_for("handover", 1, acted_on) == acted_on


@pytest.mark.parametrize("refusal", [MemberPresenceRequired(), MembershipPaused(), AccountDeletionPending(),
                                     RequesterBlocked("Restricted."), CommunityError("minor_not_admitted", "No."),
                                     CommunityError("added_later", "Exact.")])
def test_a_refusal_is_neutral_for_handover_staff_and_exact_for_a_manager(monkeypatch, refusal):
    monkeypatch.setattr(privacy, "may_see_rules", lambda viewer, _: viewer == "manager")
    with pytest.raises(privacy.LendingRulesNotMet) as told:
        with privacy.private_refusals("handover", 1):
            raise refusal
    assert told.value.detail["code"] == "lending_rules"
    with pytest.raises(type(refusal)):
        with privacy.private_refusals("manager", 1):
            raise refusal


def test_what_staff_act_on_is_not_hidden(monkeypatch):
    monkeypatch.setattr(privacy, "may_see_rules", lambda *_: False)
    for refusal in (WaiverAcceptanceRequired(), PresenceRequired(), OverdueLoanBlock(), ValueError("x")):
        with pytest.raises(type(refusal)):
            with privacy.private_refusals("handover", 1):
                raise refusal
