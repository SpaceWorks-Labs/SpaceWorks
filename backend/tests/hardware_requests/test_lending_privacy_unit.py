"""Only someone who may manage members is told why a borrower cannot borrow."""
from types import SimpleNamespace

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


def test_the_borrower_reads_the_exact_reason_about_themself(monkeypatch):
    monkeypatch.setattr(privacy, "may_see_rules", lambda *_: False)
    me = SimpleNamespace(pk=7)
    assert privacy.reason_for(me, 1, "term_lapsed", 7) == "term_lapsed"
    assert privacy.reason_for(me, 1, "term_lapsed", 8) == privacy.reason_for(me, 1, "term_lapsed") == "lending_rules"
    with pytest.raises(MembershipPaused):
        with privacy.private_refusals(me, 1, lambda: 7):
            raise MembershipPaused()
    with pytest.raises(privacy.LendingRulesNotMet):
        with privacy.private_refusals(me, 1, lambda: 8):
            raise MembershipPaused()
    # An anonymous viewer has no pk, and a request without a requester no borrower: neither is "the same person".
    assert privacy.reason_for(SimpleNamespace(pk=None), 1, "term_lapsed", None) == "lending_rules"
    data = {"failure_code": "membership_required", "failure_detail": "Exact."}
    hide_private_failure(data, me, 1, 7)
    assert data["failure_code"] == "membership_required"


def test_who_the_borrower_is_is_asked_only_for_a_personal_code(monkeypatch):
    monkeypatch.setattr(privacy, "may_see_rules", lambda viewer, _: viewer == "manager")

    def asked():
        raise AssertionError("not needed")

    assert privacy.shown_code("handover", 1, "overdue_block", asked) == "overdue_block"
    assert privacy.shown_code("manager", 1, "term_lapsed", asked) == "term_lapsed"


def test_outside_lending_the_sentence_is_about_a_person(monkeypatch):
    monkeypatch.setattr(privacy, "may_see_rules", lambda viewer, _: viewer.pk == 1)
    manager, staff, person = (SimpleNamespace(pk=pk) for pk in (1, 2, 3))
    with pytest.raises(privacy.LendingRulesNotMet) as told:
        with privacy.refusals_about(staff, 1, person):
            raise CommunityError("minor_not_admitted", "No.")
    assert told.value.detail == {"code": "lending_rules", "detail": privacy.neutral_person_sentence()}
    for viewer, about in ((manager, person), (person, person), (None, person), (staff, None)):
        with pytest.raises(CommunityError):
            with privacy.refusals_about(viewer, 1, about):
                raise CommunityError("minor_not_admitted", "No.")
    with pytest.raises(WaiverAcceptanceRequired):  # staff act on this one themselves
        with privacy.refusals_about(staff, 1, person):
            raise WaiverAcceptanceRequired()


def test_a_staff_booking_and_registration_tell_only_what_the_actor_may_read(monkeypatch):
    from apps.bookings import access
    from apps.events import registration_access

    def refuse(*_, **__):
        raise MembershipPaused()

    monkeypatch.setattr(privacy, "may_see_rules", lambda viewer, _: viewer.pk == 1)
    monkeypatch.setattr(access, "require_active_member", refuse)
    monkeypatch.setattr(registration_access, "require_registration_access", refuse)
    manager, staff, person = (SimpleNamespace(pk=pk) for pk in (1, 2, 3))
    event = SimpleNamespace(makerspace_id=1)
    for call in (lambda actor: access.require_member_booked_for(actor, person, SimpleNamespace(pk=1)),
                 lambda actor: registration_access.require_staff_registration_access(event, person, actor)):
        with pytest.raises(privacy.LendingRulesNotMet):
            call(staff)
        with pytest.raises(MembershipPaused):
            call(manager)


def test_a_manager_limited_to_one_unit_reads_the_rules_of_that_unit_only(monkeypatch):
    """Decision 963: the member register answers 404 for somebody outside the unit, so no reason says more."""
    monkeypatch.setattr(privacy, "may_see_rules", lambda *_: True)
    monkeypatch.setattr(privacy, "is_narrowed", lambda *_: True)
    monkeypatch.setattr(privacy, "user_in_scope", lambda viewer, space, user_id, action: user_id == 2)
    lead = SimpleNamespace(pk=1)
    assert privacy.shown_code(lead, 1, "term_lapsed", 2) == "term_lapsed"
    assert privacy.shown_code(lead, 1, "term_lapsed", lambda: 3) == "lending_rules"
    assert privacy.shown_code(lead, 1, "term_lapsed") == "lending_rules"  # nobody named: nobody's unit
    assert privacy.shown_code(lead, 1, "term_lapsed", 1) == "term_lapsed"  # about themself
    assert privacy.shown_code(lead, 1, "overdue_block", 3) == "overdue_block"
