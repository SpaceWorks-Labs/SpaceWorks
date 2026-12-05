"""GAP-MEMBER3 (decisions 1150, 1169): edit-flow states of the staff volunteer-hours and credit routes.

Includes the failing-first proof that staff cannot probe account existence through `member_id`.
"""
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces.models import VolunteerCredit, VolunteerHourEntry
from tests.makerspaces.l4_helpers import features_off
from tests.money_modes.test_volunteer_credit import _today, _world
from tests.makerspaces.test_membership_j1 import user

pytestmark = pytest.mark.django_db(transaction=True)


def _client(actor):
    client = APIClient()
    client.force_authenticate(actor)
    return client


def _base(space):
    return f"/api/v1/admin/makerspaces/{space.pk}"


def test_staff_logged_hours_are_approved_at_once_and_mint_a_credit():
    space, staff, member, _plan, _m = _world(per=60)
    response = _client(staff).post(f"{_base(space)}/volunteer-hours", {
        "member_id": member.pk, "minutes": 60, "worked_on": _today().isoformat()}, format="json")
    assert response.status_code == 201 and response.data["status"] == "approved"
    assert VolunteerCredit.objects.filter(member=member).count() == 1


def test_hours_for_an_account_outside_the_space_answer_exactly_like_a_missing_account():
    """Failing first: an existing foreign account answered 400 membership_required, a missing one 404 (an oracle)."""
    space, staff, member, _plan, _m = _world(per=60)
    stranger = user("gmem3-vol-stranger")
    body = {"minutes": 60, "worked_on": _today().isoformat()}
    missing = _client(staff).post(f"{_base(space)}/volunteer-hours", {**body, "member_id": 99999999}, format="json")
    foreign = _client(staff).post(f"{_base(space)}/volunteer-hours", {**body, "member_id": stranger.pk}, format="json")
    assert missing.status_code == foreign.status_code == 404
    assert missing.data == foreign.data
    assert not VolunteerHourEntry.objects.filter(member=stranger).exists()


def test_a_pending_entry_is_decided_once_and_a_second_decision_is_409_entry_not_pending():
    space, staff, member, _plan, _m = _world(per=60)
    entry = _client(member).post(f"/api/v1/member/makerspaces/{space.pk}/volunteer-hours",
                                 {"minutes": 60, "worked_on": _today().isoformat()}, format="json").data["id"]
    url = f"{_base(space)}/volunteer-hours/{entry}/decide"
    assert _client(staff).post(url, {"approve": False, "note": "duplicate"}, format="json").status_code == 200
    again = _client(staff).post(url, {"approve": True}, format="json")
    assert (again.status_code, again.data["code"]) == (409, "entry_not_pending")
    row = VolunteerHourEntry.objects.get(pk=entry)
    assert row.status == "rejected" and not VolunteerCredit.objects.filter(member=member).exists()


def test_a_foreign_entry_and_a_missing_entry_answer_the_same_404_on_decide_and_void():
    space, staff, member, _plan, _m = _world(per=60)
    from tests.makerspaces.test_membership_j1 import space as make_space
    other, other_member = make_space("gmem3-vol-other"), user("gmem3-vol-other-member")
    entry = VolunteerHourEntry.objects.create(makerspace=other, member=other_member, minutes=60, worked_on=_today())
    mine = VolunteerHourEntry.objects.create(makerspace=space, member=member, minutes=30, worked_on=_today())
    home = _client(staff).post(f"{_base(space)}/volunteer-hours/{mine.pk}/decide", {"approve": True}, format="json")
    assert home.status_code == 200, home.data  # the home control: this route answers a real own entry with a non-404
    missing = _client(staff).post(f"{_base(space)}/volunteer-hours/{entry.pk + 999999}/decide", {"approve": True}, format="json")
    theirs = _client(staff).post(f"{_base(space)}/volunteer-hours/{entry.pk}/decide", {"approve": True}, format="json")
    assert missing.status_code == theirs.status_code == 404 and missing.data == theirs.data
    entry.refresh_from_db()
    assert entry.status == "pending"
    missing = _client(staff).post(f"{_base(space)}/volunteer-credits/{entry.pk + 999999}/void", {}, format="json")
    assert missing.status_code == 404


def test_voiding_a_credit_is_200_once_then_idempotent_with_one_audit_row_and_a_used_credit_stays_used():
    space, staff, member, _plan, _m = _world(per=60)
    _client(staff).post(f"{_base(space)}/volunteer-hours", {
        "member_id": member.pk, "minutes": 120, "worked_on": _today().isoformat()}, format="json")
    first, second = VolunteerCredit.objects.filter(member=member).order_by("pk")
    url = f"{_base(space)}/volunteer-credits/{first.pk}/void"
    assert _client(staff).post(url, {"reason": "mistake"}, format="json").status_code == 200
    assert _client(staff).post(url, {"reason": "again"}, format="json").status_code == 200
    first.refresh_from_db()
    assert (first.status, first.void_reason) == ("void", "mistake")
    assert AuditLog.objects.filter(makerspace=space, action="membership.volunteer_credit_voided").count() == 1
    VolunteerCredit.objects.filter(pk=second.pk).update(status="used", applied_at=timezone.now(), applied_amount=1)
    applied = _client(staff).post(f"{_base(space)}/volunteer-credits/{second.pk}/void", {"reason": "x"}, format="json")
    assert applied.status_code == 200
    second.refresh_from_db()
    assert second.status == "used"
    assert AuditLog.objects.filter(makerspace=space, action="membership.volunteer_credit_voided").count() == 1


def test_every_volunteer_write_route_is_404_while_the_switch_is_off_and_keeps_the_rows():
    space, staff, member, _plan, _m = _world(per=60)
    entry = VolunteerHourEntry.objects.create(makerspace=space, member=member, minutes=60, worked_on=_today())
    features_off(space, "volunteer_credit")
    assert _client(staff).post(f"{_base(space)}/volunteer-hours", {
        "member_id": member.pk, "minutes": 60, "worked_on": _today().isoformat()}, format="json").status_code == 404
    assert _client(staff).post(f"{_base(space)}/volunteer-hours/{entry.pk}/decide", {"approve": True}, format="json").status_code == 404
    assert _client(staff).post(f"{_base(space)}/volunteer-hours/import-event-shifts").status_code == 404
    assert _client(staff).post(f"{_base(space)}/volunteer-credits/{entry.pk}/void", {}, format="json").status_code == 404
    entry.refresh_from_db()
    assert entry.status == "pending"
