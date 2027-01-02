"""Decision 2408: who issues a certificate reads nothing about the recipient's account unless they manage members, and
a guest who accepts an invitation reads nothing about the sponsor staff named. Database-free.
"""
from contextlib import nullcontext
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.events.certificates import contribution_proof, item_failures, lifecycle, subjects
from apps.events.contributions.commands import active_member
from apps.events.contributions.errors import ProgrammeError
from apps.events.credentials.errors import ProgrammeConflict
from apps.groupings.eligibility import EligibilityRefused
from apps.hardware_requests import lending_privacy as privacy
from apps.makerspaces import guest_pass_staff_invites as offers
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.makerspaces.serializers_guest_invites import StaffInvitationSerializer

MANAGER, STAFF = SimpleNamespace(pk=1), SimpleNamespace(pk=2)
RECIPIENT = SimpleNamespace(pk=3, is_active=False, is_authenticated=True, access_status="restricted")
EVENT = SimpleNamespace(pk=7, makerspace_id=1, status="completed")
NEUTRAL = {"code": "lending_rules", "detail": "This person doesn't meet the rules for this. "
                                              "Someone who manages members can check."}


@pytest.fixture(autouse=True)
def rights(monkeypatch):
    monkeypatch.setattr(privacy, "may_see_rules", lambda viewer, _: getattr(viewer, "pk", None) == MANAGER.pk)
    monkeypatch.setattr(subjects, "assert_account_fence_held", lambda _: None)


def _require(monkeypatch, actor, provider):
    monkeypatch.setattr(subjects, "_role_eligibility", provider)
    prepared = SimpleNamespace(kind="role_assignment", subject_id=5, member_id=RECIPIENT.pk, name="Mira")
    return subjects.require_subject(EVENT, subject_kind="role_assignment", subject_id=5, kind="mentor_thanks",
                                    prepared=prepared, actor=actor)


def _inactive(**_):
    active_member(RECIPIENT)


def _role_ok(**_):
    return subjects.EligibleSubject("role_assignment", 5, EVENT.pk, RECIPIENT.pk, "Mira")


@pytest.fixture
def no_account(monkeypatch):
    rows = SimpleNamespace(filter=lambda *_, **__: SimpleNamespace(exists=lambda: False))
    monkeypatch.setattr("apps.accounts.models.User.objects", rows)


@pytest.mark.parametrize("provider, exact", [(_inactive, ProgrammeError), (_role_ok, ProgrammeConflict)])
def test_a_certificate_names_the_recipients_account_only_to_member_managers(monkeypatch, no_account, provider, exact):
    for reader in (STAFF, None):  # None: a worker, whose answer anybody may read later
        with pytest.raises(privacy.LendingRulesNotMet) as told:
            _require(monkeypatch, reader, provider)
        assert told.value.detail == NEUTRAL
        assert isinstance(told.value, item_failures.PERMANENT)  # one refused person never stops the batch
        assert item_failures.code_for(told.value) == "certificate_ineligible"
    for reader in (MANAGER, RECIPIENT):
        with pytest.raises(exact):
            _require(monkeypatch, reader, provider)


def test_a_reason_that_is_not_about_the_account_stays_named(monkeypatch):
    def unfinished(**_):
        raise ProgrammeConflict("Completed contribution evidence is required.", code="certificate_ineligible")
    with pytest.raises(ProgrammeConflict):
        _require(monkeypatch, STAFF, unfinished)


def test_opening_an_issued_certificate_is_neutral_too(monkeypatch):
    monkeypatch.setattr(contribution_proof, "require_current", lambda _: active_member(RECIPIENT))
    row = SimpleNamespace(event=EVENT, recipient_member_id=RECIPIENT.pk)
    for reader in (STAFF, None):
        with pytest.raises(privacy.LendingRulesNotMet):
            lifecycle._eligible(row, None, actor=reader)
    for reader in (MANAGER, RECIPIENT):
        with pytest.raises(ProgrammeError):
            lifecycle._eligible(row, None, actor=reader)


def _accept(monkeypatch, *, member=True, eligible=True, staff_may=True, issue=None):
    guest, sponsor = SimpleNamespace(pk=9), SimpleNamespace(pk=4)
    row = SimpleNamespace(pk=6, invited_by=SimpleNamespace(is_active=True), product_id=None, day=None, sponsor=sponsor,
                          save=lambda **_: None)
    rows = SimpleNamespace(first=lambda: row)
    rows.select_for_update = rows.filter = lambda **_: rows

    def membership(*_):
        if not member:
            raise GuestPassError("sponsor_not_member", "The sponsor must be an active member.")

    def rule(*_, **__):
        if not eligible:
            raise EligibilityRefused(SimpleNamespace(reason="Staff only.", code="staff_only"))
    monkeypatch.setattr(offers, "transaction", SimpleNamespace(atomic=nullcontext))
    monkeypatch.setattr(offers, "require_membership_feature_locked", lambda space, _: space)
    monkeypatch.setattr(offers, "for_person", lambda *_: rows)
    monkeypatch.setattr(offers, "rbac", SimpleNamespace(can=lambda *_: staff_may))
    monkeypatch.setattr(offers, "_require_as_read", lambda *_: None)
    monkeypatch.setattr(offers, "sponsor_membership", membership)
    monkeypatch.setattr(offers, "require_eligible", rule)
    monkeypatch.setattr(offers, "issue_staff_pass", issue or (lambda *_, **__: ("pass", True)))
    monkeypatch.setattr(offers, "audit", SimpleNamespace(record=lambda *_, **__: None))
    return offers.accept(guest, SimpleNamespace(pk=1), 6, amount=Decimal(0))


@pytest.mark.parametrize("cause", [{"member": False}, {"eligible": False}, {"staff_may": False}])
def test_a_guest_reads_only_that_the_invitation_ended(monkeypatch, cause):
    with pytest.raises(GuestPassError) as told:
        _accept(monkeypatch, **cause)
    assert (told.value.status_code, told.value.detail) == (404, {
        "code": "invitation_closed",
        "detail": "This invitation can't be used any more. Ask the people at the space for a new one."})


@pytest.mark.parametrize("cause, blocked", [
    ({}, ""), ({"member": False}, "sponsor"), ({"eligible": False}, "sponsor"), ({"staff_may": False}, "sender")])
def test_a_dead_offer_leaves_the_guests_list_and_is_marked_for_the_desk(monkeypatch, cause, blocked):
    try:
        _accept(monkeypatch, **cause)  # sets the scene; what it answers is tested above
    except GuestPassError:
        assert blocked
    sponsor, sender = SimpleNamespace(pk=4, display_name="Sam", username="sam"), SimpleNamespace(is_active=True)
    row = SimpleNamespace(pk=6, id=6, origin="staff", invited_by=sender, invited_by_id=1, sponsor=sponsor, sponsor_id=4,
                          product_id=None, email="guest@example.test", day=None, valid_until=None, created_at=None)

    class Rows(list):
        order_by = select_related = lambda self, *_: self
    space = SimpleNamespace(pk=1)
    monkeypatch.setattr(offers, "for_person", lambda *_: Rows([row]))
    monkeypatch.setattr(offers, "listed", lambda *_: Rows([row]))
    assert offers.for_guest(object(), space) == ([] if blocked else [row])
    [shown] = StaffInvitationSerializer(offers.for_desk(object(), space, 100), many=True).data
    assert shown["blocked_by"] == blocked
    assert "Staff only." not in str(shown) and "active member" not in str(shown)


def test_a_guest_still_reads_their_own_reason(monkeypatch):
    def refuse(*_, **__):
        raise GuestPassError("visit_cap_reached", "This guest has reached the visit limit.")
    with pytest.raises(GuestPassError) as told:
        _accept(monkeypatch, issue=refuse)
    assert told.value.error_code == "visit_cap_reached"
    assert _accept(monkeypatch) == "pass"
