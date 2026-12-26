"""Volunteer hours and credits over every live status and command, through the real services."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.makerspaces import volunteer_credit as credits
from apps.makerspaces import volunteer_hours as hours
from apps.makerspaces.community_policy import CommunityError
from apps.makerspaces.guards import SurfaceOff
from apps.makerspaces.models import VolunteerCredit, VolunteerHourEntry
from rest_framework.exceptions import ValidationError
from tests.census.generated_makerspaces_census_D10 import FAMILIES, parameters
from tests.census.makerspaces_support_census_D10 import audit_row, audits_since, messages, today, world
from tests.census.support_census_D10 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]
ENTRY, CREDIT = FAMILIES[0], FAMILIES[1]
ENTRY_DECISION = {"pending": None, "approved": True, "rejected": False}  # a new live choice KeyErrors here
CREDIT_EVENTS = {"available", "used", "void"}


def logged(w, **extra):
    return hours.log_hours(w.member, w.space, w.member, minutes=60, worked_on=today(w.space), **extra)


def minted(w):
    """One real available credit: 60 staff-logged minutes convert under the policy."""
    hours.log_hours(w.actor, w.space, w.member, minutes=60, worked_on=today(w.space), by_staff=True)
    return VolunteerCredit.objects.get(makerspace=w.space, member=w.member)


def credit_row(w, state):
    credit = minted(w)
    if state == "void":
        credits.void_credit(w.actor, credit, "seed")
    elif state == "used":
        _net, used = credits.reduce_charge(w.space, w.member, Decimal("20"), w.currency, term_days=30)
        credits.stamp_applied(w.actor, w.space, used, None)
    else:
        assert state == "available"
    return VolunteerCredit.objects.get(pk=credit.pk)


def test_live_status_choices_have_a_reviewed_policy():
    assert set(dict.fromkeys(state for state, _ in parameters(ENTRY))) == set(ENTRY_DECISION)
    assert {state for state, _ in parameters(CREDIT)} == CREDIT_EVENTS


@pytest.mark.parametrize("state,command", parameters(ENTRY))
def test_hours_review_from_every_live_state_and_decision(state, command):
    w = world()
    entry = logged(w)
    decision = ENTRY_DECISION[state]
    if decision is not None:
        hours.review_entry(w.actor, entry, approve=decision)
    entry = VolunteerHourEntry.objects.get(pk=entry.pk)
    assert entry.status == state
    old = VolunteerHourEntry.objects.filter(pk=entry.pk).values().get()
    credit_count, before, audit_offset = VolunteerCredit.objects.count(), snapshot(), AuditLog.objects.count()
    approve = command == "approve"
    note = "  " + "n" * 250 + "  "
    if state != "pending":
        with pytest.raises(CommunityError) as failure:
            hours.review_entry(w.actor, entry, approve=approve, note=note)
        assert (failure.value.status_code, failure.value.error_code) == (409, "entry_not_pending")
        assert messages(failure.value.detail) == {"code": "entry_not_pending",
                                                  "detail": "This entry has already been decided."}
        assert snapshot() == before
        return
    started = timezone.now()
    result = hours.review_entry(w.actor, entry, approve=approve, note=note)
    saved = VolunteerHourEntry.objects.filter(pk=entry.pk).values().get()
    assert started <= saved["reviewed_at"] <= timezone.now()
    assert (result.pk, result.status) == (entry.pk, "approved" if approve else "rejected")
    assert saved == {**old, "status": result.status, "reviewed_by_id": w.actor.pk,
                     "reviewed_at": saved["reviewed_at"], "review_note": "n" * 200}
    expected = [audit_row(w.actor, w.space, "membership.volunteer_hours_decided", entry,
                          {"approved": approve, "minutes": 60})]
    if approve:
        credit = VolunteerCredit.objects.get()
        assert VolunteerCredit.objects.count() == credit_count + 1
        assert VolunteerCredit.objects.filter(pk=credit.pk).values().get() == {
            "id": credit.pk, "makerspace_id": w.space.pk, "member_id": w.member.pk, "minutes_converted": 60,
            "kind": "discount", "amount": Decimal("5"), "days": 0, "currency": w.currency, "status": "available",
            "applied_payment_id": None, "applied_renewal_term_id": None, "applied_renewal_currency": "",
            "applied_amount": None, "applied_at": None, "split_from_id": None,
            "void_reason": "", "created_by_id": w.actor.pk, "created_at": credit.created_at}
        expected.append(audit_row(w.actor, w.space, "membership.volunteer_credit_created", credit,
                                  {"minutes": 60, "kind": "discount"}))
    else:
        assert VolunteerCredit.objects.count() == credit_count
    assert audits_since(audit_offset) == expected
    # The decision is final: a replay is the same typed refusal and changes nothing.
    after = snapshot()
    with pytest.raises(CommunityError) as replay:
        hours.review_entry(w.actor, entry, approve=approve)
    assert (replay.value.status_code, replay.value.error_code) == (409, "entry_not_pending")
    assert snapshot() == after


@pytest.mark.parametrize("volunteer", [True, False])
@pytest.mark.parametrize("by_staff", [False, True])
def test_log_hours_pending_or_staff_approved_and_refusals(by_staff, volunteer):
    w = world(volunteer=volunteer)
    submitter = w.actor if by_staff else w.member
    offset, started = AuditLog.objects.count(), timezone.now()
    if not volunteer and not by_staff:  # switched off: a member's own claim is refused and writes nothing
        untouched = snapshot()
        with pytest.raises(SurfaceOff) as off:
            hours.log_hours(submitter, w.space, w.member, minutes=60, worked_on=today(w.space))
        assert (off.value.kind, off.value.key) == ("feature", "membership.volunteer_credit")
        assert snapshot() == untouched
        return
    entry = hours.log_hours(submitter, w.space, w.member, minutes=60, worked_on=today(w.space),
                            description="  Bench cleanup  ", by_staff=by_staff)
    saved = VolunteerHourEntry.objects.filter(pk=entry.pk).values().get()
    assert saved == {
        "id": entry.pk, "makerspace_id": w.space.pk, "member_id": w.member.pk, "minutes": 60,
        "worked_on": today(w.space), "description": "Bench cleanup", "source": "manual", "source_ref": None,
        "status": "approved" if by_staff else "pending", "submitted_by_id": submitter.pk,
        "reviewed_by_id": submitter.pk if by_staff else None, "reviewed_at": saved["reviewed_at"],
        "review_note": "", "created_at": saved["created_at"]}
    assert (saved["reviewed_at"] is not None) == by_staff
    expected = [audit_row(submitter, w.space, "membership.volunteer_hours_logged", entry,
                          {"minutes": 60, "by_staff": by_staff})]
    minted_credits = VolunteerCredit.objects.filter(makerspace=w.space)
    if by_staff and volunteer:
        credit = minted_credits.get()
        expected.append(audit_row(submitter, w.space, "membership.volunteer_credit_created", credit,
                                  {"minutes": 60, "kind": "discount"}))
    else:
        assert not minted_credits.exists()  # pending, or the capability is off: nothing converts
    assert audits_since(offset) == expected
    assert saved["created_at"] >= started
    stranger = type(w.member).objects.create_user(username="d10-ms-stranger-" + w.member.username[-12:], password=None)
    before = snapshot()
    bad = {"minutes": 0, "worked_on": today(w.space)}
    for kwargs, field, message in (
            (bad, "minutes", "Give between 1 and 1440 minutes."),
            ({**bad, "minutes": 1441}, "minutes", "Give between 1 and 1440 minutes."),
            ({"minutes": 60, "worked_on": today(w.space) + timedelta(days=1)}, "worked_on",
             "Hours cannot be logged for a future day.")):
        with pytest.raises(ValidationError) as failure:
            hours.log_hours(submitter, w.space, w.member, by_staff=by_staff, **kwargs)
        assert messages(failure.value.detail) == {field: message}
        assert snapshot() == before
    with pytest.raises(CommunityError) as refused:
        hours.log_hours(submitter, w.space, stranger, minutes=60, worked_on=today(w.space), by_staff=by_staff)
    assert (refused.value.status_code, refused.value.error_code) == (403, "membership_required")
    assert messages(refused.value.detail)["detail"] == "Volunteer hours belong to an active member of this space."
    assert snapshot() == before


@pytest.mark.parametrize("state,command", parameters(CREDIT))
def test_credit_from_every_live_state_and_command(state, command):
    w = world()
    credit = credit_row(w, state)
    assert credit.status == state
    old = VolunteerCredit.objects.filter(pk=credit.pk).values().get()
    before, offset = snapshot(), AuditLog.objects.count()
    if command == "void":
        result = credits.void_credit(w.actor, credit, "  Desk fix  ")
        saved = VolunteerCredit.objects.filter(pk=credit.pk).values().get()
        assert result.pk == credit.pk
        if state != "available":
            # Reviewed policy: only an available credit can be voided; anything else is a silent no-op.
            assert (saved, result.status, snapshot()) == (old, state, before)
            return
        assert saved == {**old, "status": "void", "void_reason": "Desk fix"}
        assert audits_since(offset) == [audit_row(w.actor, w.space, "membership.volunteer_credit_voided",
                                                  credit, {})]
        return
    net, used = credits.reduce_charge(w.space, w.member, Decimal("20"), w.currency, term_days=30)
    assert VolunteerCredit.objects.filter(pk=credit.pk).values().get() == old  # reduce itself never writes
    if state != "available":
        assert (net, used, snapshot()) == (Decimal("20"), [], before)
        return
    assert (net, used) == (Decimal("15"), [(credit.pk, Decimal("5"))])
    assert snapshot() == before
    credits.stamp_applied(w.actor, w.space, used, None)
    saved = VolunteerCredit.objects.filter(pk=credit.pk).values().get()
    assert saved == {**old, "status": "used", "applied_payment_id": None, "applied_amount": Decimal("5"),
                     "applied_at": saved["applied_at"]}
    assert saved["applied_at"] is not None
    assert audits_since(offset) == [audit_row(w.actor, w.space, "membership.volunteer_credit_applied", credit, {
        "payment_id": None, "applied_amount": str(used[0][1]), "renewal_term_id": None, "currency": ""})]


def test_convert_blocks_remainder_and_void_never_reminted():
    w = world()
    offset = AuditLog.objects.count()
    hours.log_hours(w.actor, w.space, w.member, minutes=150, worked_on=today(w.space), by_staff=True)
    rows = list(VolunteerCredit.objects.filter(makerspace=w.space))
    assert [(row.minutes_converted, row.kind, row.amount) for row in rows] == [(60, "discount", Decimal("5"))] * 2
    assert [item[0] for item in audits_since(offset)].count("membership.volunteer_credit_created") == 2
    assert credits.convert_available_minutes(w.actor, w.space, w.member) == []  # 30 left over: no whole block
    hours.log_hours(w.actor, w.space, w.member, minutes=30, worked_on=today(w.space), by_staff=True)
    assert VolunteerCredit.objects.filter(makerspace=w.space).count() == 3
    # A voided credit still consumed its minutes: converting again must not mint it back.
    credits.void_credit(w.actor, rows[0], "Desk correction")
    before = snapshot()
    assert credits.convert_available_minutes(w.actor, w.space, w.member) == []
    assert snapshot() == before
    for kwargs in ({"volunteer": False}, {"amount": 0}, {"block": 0}):
        off = world(**kwargs)
        hours.log_hours(off.actor, off.space, off.member, minutes=120, worked_on=today(off.space), by_staff=True)
        assert not VolunteerCredit.objects.filter(makerspace=off.space).exists()
        assert credits.convert_available_minutes(off.actor, off.space, off.member) == []
        assert credits.reduce_charge(off.space, off.member, Decimal("20"), off.currency, term_days=30) == (
            Decimal("20"), [])


@pytest.mark.parametrize("kind,gross,floor,left", [
    ("discount", "3", "0", {"amount": Decimal("2"), "days": 0, "applied": Decimal("3")}),
    # One of two free days used: the unused day stays as money (decision B06), in the space's currency.
    ("free_days", "30", "29", {"kind": "discount", "amount": Decimal("1"), "days": 0, "applied": Decimal("1")}),
])
def test_partial_application_splits_and_stamps(kind, gross, floor, left):
    w = world(kind=kind, amount=5 if kind == "discount" else 0, days=2 if kind == "free_days" else 0)
    credit = minted(w)
    offset = AuditLog.objects.count()
    net, used = credits.reduce_charge(w.space, w.member, Decimal(gross), w.currency, term_days=30,
                                      floor=Decimal(floor))
    assert used == [(credit.pk, left["applied"])]
    assert net == Decimal(gross) - left["applied"]
    remainder = VolunteerCredit.objects.get(split_from=credit)
    assert VolunteerCredit.objects.filter(pk=remainder.pk).values().get() == {
        "id": remainder.pk, "makerspace_id": w.space.pk, "member_id": w.member.pk, "minutes_converted": 0,
        "kind": left.get("kind", kind), "amount": left["amount"], "days": left["days"],
        "currency": w.currency.lower() if "kind" in left else credit.currency,
        "status": "available", "applied_payment_id": None, "applied_renewal_term_id": None,
        "applied_renewal_currency": "", "applied_amount": None, "applied_at": None,
        "split_from_id": credit.pk, "void_reason": "", "created_by_id": credit.created_by_id,
        "created_at": remainder.created_at}
    credits.stamp_applied(w.actor, w.space, used, None)
    credit.refresh_from_db()
    assert (credit.status, credit.applied_amount, credit.applied_payment_id) == ("used", left["applied"], None)
    assert [item[0] for item in audits_since(offset)] == ["membership.volunteer_credit_applied"]
