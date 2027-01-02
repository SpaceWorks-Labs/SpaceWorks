"""Decision 2408: whoever acts for another person reads that person's rules only when they manage members.

Database-free; `test_personal_refusal_flow_guard` finds the places. The check-in, team and walk-in paths have PostgreSQL tests beside their features.
"""
from contextlib import nullcontext
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from apps.events.serializers_checkin_offline import OfflineCheckInResultSerializer
from apps.hardware_requests import lending_privacy as privacy
from apps.machines import sessions_rules
from apps.makerspaces.community_policy import CommunityError
from apps.presence.guard import (
    MemberPresenceRequired, MembershipPaused, PresenceRequired, WaiverAcceptanceRequired)

MANAGER, STAFF = SimpleNamespace(pk=1), SimpleNamespace(pk=2)
MACHINE = SimpleNamespace(pk=5, makerspace_id=1, makerspace=object())


@pytest.fixture(autouse=True)
def rights(monkeypatch):
    monkeypatch.setattr(privacy, "may_see_rules", lambda viewer, _: getattr(viewer, "pk", None) == MANAGER.pk)


def _member(**fields):
    return SimpleNamespace(**{"pk": 3, "is_active": True, "access_status": "active", **fields})


def _start(monkeypatch, actor, member, refusal=None):
    def presence(*_):
        raise refusal
    monkeypatch.setattr("apps.makerspaces.minors_guard.require_minor_clearance", lambda *_, **__: None)
    monkeypatch.setattr("apps.presence.guest_guard.require_member_or_guest", presence)
    sessions_rules.require_can_start(MACHINE, member, actor=actor)


@pytest.mark.parametrize("member, refusal, code", [
    (_member(access_status="restricted"), None, "member_restricted"),
    (_member(), MembershipPaused(), "membership_paused"),
    (_member(), MemberPresenceRequired(), "membership_required"),
])
def test_a_session_started_for_a_member_names_the_rule_only_to_a_member_manager(monkeypatch, member, refusal, code):
    with pytest.raises(privacy.LendingRulesNotMet) as told:
        _start(monkeypatch, STAFF, member, refusal)
    assert told.value.detail == {"code": "lending_rules", "detail": privacy.neutral_person_sentence()}
    for reader in (MANAGER, member, None):  # None: a device, which answers the member at the machine
        with pytest.raises(sessions_rules.SessionRefused) as exact:
            _start(monkeypatch, reader, member, refusal)
        assert exact.value.code == code


@pytest.mark.parametrize("refusal, code", [
    (WaiverAcceptanceRequired(), "waiver_acceptance_required"), (PresenceRequired(), "presence_required")])
def test_what_the_person_at_the_machine_can_settle_stays_named(monkeypatch, refusal, code):
    with pytest.raises(sessions_rules.SessionRefused) as told:
        _start(monkeypatch, STAFF, _member(), refusal)
    assert told.value.code == code


def test_a_minor_rule_at_a_machine_is_neutral_too(monkeypatch):
    def refuse(*_, **__):
        raise CommunityError("minor_machines_not_allowed", "Exact.", 403)
    monkeypatch.setattr("apps.makerspaces.minors_guard.require_minor_clearance", refuse)
    with pytest.raises(privacy.LendingRulesNotMet):
        sessions_rules.require_can_start(MACHINE, _member(), actor=STAFF)
    with pytest.raises(CommunityError):
        sessions_rules.require_can_start(MACHINE, _member(), actor=MANAGER)


def test_supervised_use_names_a_missing_membership_only_to_a_member_manager(monkeypatch):
    from apps.machines import supervised
    from apps.makerspaces.models import MakerspaceMembership

    guest = _member(account_kind="member")
    session = SimpleNamespace(pk=8, instructor_id=STAFF.pk, makerspace_id=1, makerspace=object(), machine=MACHINE)
    monkeypatch.setattr(supervised, "_locked", lambda row: row)
    for name in ("require_supervised", "_lead", "_open", "_require_still_instructs", "require_member_account"):
        monkeypatch.setattr(supervised, name, lambda *_: None)
    monkeypatch.setattr(MakerspaceMembership.objects, "filter", lambda **_: SimpleNamespace(exists=lambda: False))
    monkeypatch.setattr("apps.makerspaces.guest_pass_queries.active_pass_for", lambda *_: None)
    add = supervised.add_supervisee.__wrapped__
    with pytest.raises(privacy.LendingRulesNotMet) as told:
        add(session, guest, actor=STAFF)
    assert told.value.detail == {"code": "lending_rules", "detail": privacy.neutral_person_sentence()}
    for reader in (MANAGER, guest):
        with pytest.raises(sessions_rules.SessionRefused) as exact:
            add(session, guest, actor=reader)
        assert exact.value.code == "guest_pass_machines_not_allowed"


@pytest.mark.parametrize("closing", [True, False], ids=["deletion requested", "restricted"])
def test_a_voucher_reads_nothing_about_the_applicants_account(monkeypatch, closing):
    from apps.accounts.account_obligations import AccountDeletionPending
    from apps.makerspaces import membership_admission as admission, membership_admission_payments as payments
    from apps.makerspaces.membership_admission_settings import AdmissionError

    def lock(user):
        if closing:
            raise AccountDeletionPending()
        return user
    applicant = _member(access_status="restricted")
    row = SimpleNamespace(makerspace=object(), makerspace_id=1, selected_plan=None, user=applicant, expires_at=None,
                          approved_at=datetime.now(UTC), state="requested")
    policy = SimpleNamespace(payment_timing="after_activation")
    monkeypatch.setattr(admission, "lock_obligation_owner", lock)
    monkeypatch.setattr(admission, "vouching_on", lambda *_: False)
    monkeypatch.setattr(payments, "charge_admission", lambda *_: None)
    monkeypatch.setattr("apps.makerspaces.membership_plan_policy.plan_policy", lambda *_: policy)
    monkeypatch.setattr("apps.makerspaces.membership_join_order.effective_order", lambda *_: "approval_first")
    with pytest.raises(privacy.LendingRulesNotMet) as told:
        admission.advance(STAFF, row, policy)
    assert told.value.detail == {"code": "lending_rules", "detail": privacy.neutral_person_sentence()}
    for reader in (MANAGER, applicant, None):  # None: a settled payment, whose worker needs the exact refusal
        with pytest.raises(AccountDeletionPending if closing else AdmissionError):
            admission.advance(reader, row, policy)


def test_a_returning_walk_in_refused_a_pass_is_neutral_at_the_desk(monkeypatch):
    from apps.makerspaces import walk_in_matching
    from apps.makerspaces.models import MakerspaceMembership

    person = SimpleNamespace(pk=3, access_status="active", AccessStatus=SimpleNamespace(ACTIVE="active"))

    def refuse(*_, **_more):
        raise CommunityError("guardian_consent_expired", "Exact.", 403)
    monkeypatch.setattr(walk_in_matching, "matching_walk_ins", lambda *_: [person])
    monkeypatch.setattr(MakerspaceMembership.objects, "filter", lambda **_: SimpleNamespace(first=lambda: None))
    monkeypatch.setattr("apps.makerspaces.guest_pass_queries.active_pass_for", lambda *_: None)
    monkeypatch.setattr("apps.makerspaces.walk_in_services.walk_in_creates_guest_pass", lambda *_: True)
    monkeypatch.setattr("apps.makerspaces.guest_pass_issue.issue_staff_pass", refuse)
    space = SimpleNamespace(pk=1)
    with pytest.raises(privacy.LendingRulesNotMet):
        walk_in_matching.use_existing(STAFF, space, 3, "0151 234567")
    with pytest.raises(CommunityError):
        walk_in_matching.use_existing(MANAGER, space, 3, "0151 234567")


def test_the_offline_answer_may_carry_the_neutral_outcome():
    assert privacy.LENDING_RULES in OfflineCheckInResultSerializer().fields["outcome"].choices


def test_offline_sync_answers_the_neutral_outcome(monkeypatch):
    from apps.events import services_checkin_sync as sync

    def refuse(*_, **__):
        raise privacy.LendingRulesNotMet()
    event = SimpleNamespace(status="published", Status=SimpleNamespace(PUBLISHED="published", COMPLETED="completed"))
    item = {"operation_id": uuid4(), "checkin_token": "opaque", "reported_occurred_at": datetime.now(UTC)}
    monkeypatch.setattr(sync, "reported_time_is_valid", lambda *_, **__: True)
    monkeypatch.setattr(sync, "_registration_for", lambda *_, **__: SimpleNamespace(status="registered"))
    monkeypatch.setattr(sync.transaction, "atomic", nullcontext)
    monkeypatch.setattr(sync, "mark_attended_with_event", refuse)
    assert sync._process(event, item, lease={}, actor=None, source="offline_sync", session_id=None,
                         station_version=None, used=False) == {
        "operation_id": item["operation_id"], "outcome": "lending_rules"}
