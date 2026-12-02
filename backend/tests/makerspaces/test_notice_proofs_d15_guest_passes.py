"""D15 notice proofs for guest passes: issued and ending go to the holder, the sponsor notice goes to the sponsor.

Each test drives the real writer (the staff issue path, the hourly sweep, the pass-end outstanding-items sweep) and
asserts the persisted NotificationEnvelope rows: exact recipient set, exact count, and that a replayed or refused
transition adds none.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.hardware_requests import guest_liability
from apps.hardware_requests.models import HardwareRequest
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces import guest_pass_issue, guest_pass_sweeps
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.makerspaces.models import GuestPass
from tests.hardware_requests.test_guest_lending_223 import _incidents_on, _loan
from tests.makerspaces.test_guest_passes import _space, _sponsor
from tests.makerspaces.test_membership_j1 import manager, user

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_notifications]


def _rows(space, event):
    return NotificationEnvelope.objects.filter(makerspace=space, event=event)


def test_guest_pass_issued_reaches_only_the_holder_once_and_a_replayed_or_refused_issue_adds_none():
    space = _space("d15-gp-issued")
    staff, sponsor = manager(space), _sponsor(space)
    guest, member_guest = user("d15-gp-guest"), user("d15-gp-member-guest")
    row, created = guest_pass_issue.issue_staff_pass(staff, space, guest, sponsor=sponsor, operation_id="d15-op-1")
    assert created
    rows = _rows(space, "guest_pass_issued")
    assert rows.count() == 1
    envelope = rows.get()
    assert envelope.recipient_id == guest.pk  # the holder, never the sponsor or the issuing staff
    assert envelope.audience == "requester"
    assert envelope.source_kind == "membership.guest_pass"
    assert envelope.source_id == str(row.pk)
    replay, created_again = guest_pass_issue.issue_staff_pass(
        staff, space, guest, sponsor=sponsor, operation_id="d15-op-1")
    assert replay.pk == row.pk and not created_again
    assert _rows(space, "guest_pass_issued").count() == 1
    with pytest.raises(GuestPassError):  # one pass per guest per day
        guest_pass_issue.issue_staff_pass(staff, space, guest)
    assert _rows(space, "guest_pass_issued").count() == 1
    with pytest.raises(GuestPassError):  # an active member needs no pass
        guest_pass_issue.issue_staff_pass(staff, space, sponsor)
    assert set(_rows(space, "guest_pass_issued").values_list("recipient_id", flat=True)) == {guest.pk}
    assert member_guest.pk


def test_guest_pass_expiring_reaches_only_the_holder_ending_within_the_hour_once_per_window():
    space = _space("d15-gp-expiring")
    staff = manager(space)
    ending, later, ended = user("d15-gp-ending"), user("d15-gp-later"), user("d15-gp-ended")
    soon_row, _ = guest_pass_issue.issue_staff_pass(staff, space, ending)
    later_row, _ = guest_pass_issue.issue_staff_pass(staff, space, later)
    ended_row, _ = guest_pass_issue.issue_staff_pass(staff, space, ended)
    now = timezone.now()
    GuestPass.objects.filter(pk=soon_row.pk).update(valid_until=now + timedelta(minutes=30))
    GuestPass.objects.filter(pk=later_row.pk).update(valid_until=now + timedelta(hours=5))
    GuestPass.objects.filter(pk=ended_row.pk).update(
        valid_from=now - timedelta(hours=5), valid_until=now - timedelta(minutes=1))
    assert not _rows(space, "guest_pass_expiring").exists()
    counts = guest_pass_sweeps.run_guest_pass_sweeps()
    assert counts["notified"] == 1
    rows = _rows(space, "guest_pass_expiring")
    assert rows.count() == 1
    envelope = rows.get()
    assert envelope.recipient_id == ending.pk
    assert envelope.audience == "requester"
    assert envelope.source_kind == "membership.guest_pass"
    assert envelope.source_id == str(soon_row.pk)
    assert guest_pass_sweeps.run_guest_pass_sweeps()["notified"] == 0  # the same window is never notified twice
    assert _rows(space, "guest_pass_expiring").count() == 1


def test_guest_pass_sponsor_notice_reaches_only_the_sponsor_once_and_a_replayed_sweep_or_day_pass_adds_none():
    space = _space("d15-gp-sponsor")
    _incidents_on(space)
    sponsor, guest, walk = _sponsor(space), user("d15-gp-sponsored"), user("d15-gp-day")
    row, _ = guest_pass_issue.issue_sponsored_pass(sponsor, space, guest)
    day_row, _ = guest_pass_issue.issue_staff_pass(manager(space), space, walk)  # no sponsor: a plain day pass
    loan = _loan(space, guest, status=HardwareRequest.Status.ISSUED, issued_at=timezone.now() - timedelta(hours=2))
    _loan(space, walk, status=HardwareRequest.Status.ISSUED, issued_at=timezone.now() - timedelta(hours=2))
    ended = dict(valid_from=timezone.now() - timedelta(hours=3), valid_until=timezone.now() - timedelta(minutes=1))
    GuestPass.objects.filter(pk__in=[row.pk, day_row.pk]).update(**ended)
    assert not _rows(space, "guest_pass_sponsor_notice").exists()
    assert guest_liability.record_outstanding_at_pass_end(makerspace=space) == 1
    rows = _rows(space, "guest_pass_sponsor_notice")
    assert rows.count() == 1
    envelope = rows.get()
    assert envelope.recipient_id == sponsor.pk  # the sponsor, never the guest holding the items
    assert envelope.audience == "requester"
    assert envelope.source_kind == "membership.guest_pass"
    assert envelope.source_id == str(row.pk)
    assert envelope.context["reason"] == "items_outstanding"
    assert loan.pk
    assert guest_liability.record_outstanding_at_pass_end(makerspace=space) == 0  # replay: one notice per (pass, loan)
    assert _rows(space, "guest_pass_sponsor_notice").count() == 1  # the unsponsored day pass never notifies a sponsor
