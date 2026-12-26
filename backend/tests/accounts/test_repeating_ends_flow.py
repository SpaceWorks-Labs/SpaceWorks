"""Decision 2264: gift pledges and report schedules end with the account; past payments stay (PostgreSQL)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts import account_deletion
from apps.accounts.repeating_ends import end_for_deleted_accounts
from apps.audit.models import AuditLog
from apps.operations.models import ReportSchedule
from apps.payments.donations.pledges import due_pledge_ids
from apps.payments.models import Donation, DonationPledge, Payment
from tests.accounts import deletion_factories as f
from tests.accounts.test_support_m1d import account, due, m1d_config, proven  # noqa: F401
from tests.accounts.ua1_helpers import merged_shell

pytestmark = pytest.mark.django_db


def _pledge(space, person, **extra):
    today = timezone.localdate()
    return DonationPledge.objects.create(makerspace=space, donor=person, created_by=person, donor_name="Private",
                                         amount=Decimal("20"), currency="INR", starts_on=today, next_due_on=today, **extra)


def _schedule(space, creator, *emails):
    return ReportSchedule.objects.create(makerspace=space, created_by=creator, report_key="summary",
                                         next_run_at=timezone.now() + timedelta(days=1), recipient_emails=list(emails))


def _status(*rows):
    for row in rows:
        row.refresh_from_db()
    return [row.status for row in rows]


def test_deleting_an_account_ends_its_pledges_and_report_schedules_and_nobody_elses():
    person, other, space, second = account(), account(), f.space(), f.space()
    mine, paused = _pledge(space, person), _pledge(second, person, status="paused")
    theirs = _pledge(space, other)
    gift = Donation.objects.create(makerspace=space, donor=person, created_by=other, amount="10.00", currency="usd")
    paid = Payment.objects.create(makerspace=space, member=person, subject_type="donation", subject_id=gift.pk,
                                  amount="10.00", currency="usd", created_by=other)
    Payment.objects.filter(pk=paid.pk).update(status=Payment.Status.PAID_ONLINE)
    own, shared = _schedule(space, person), _schedule(space, other, person.email.upper(), "board@example.test")

    account_deletion.request_deletion(proven(person))  # the recurring-gifts switch is off here: it must not matter

    assert _status(mine, paused, theirs) == ["cancelled", "cancelled", "active"]
    assert mine.cancelled_at is not None
    assert AuditLog.objects.filter(action="pledge.cancelled", target_id=str(mine.pk)).count() == 1
    own.refresh_from_db()
    shared.refresh_from_db()
    assert (own.is_active, shared.is_active, shared.recipient_emails) == (False, True, ["board@example.test"])
    paid.refresh_from_db()
    assert paid.status == Payment.Status.PAID_ONLINE


def test_accounts_deleted_earlier_are_caught_up_once():
    gone, merged, other, space = account(), account(), account(), f.space()
    old, shell, live = _pledge(space, gone), _pledge(space, merged), _pledge(space, other)
    schedule = _schedule(space, gone)
    due(gone)
    merged_shell(merged, gone)
    assert old.pk not in due_pledge_ids(50, timezone.localdate())

    for _ in range(2):
        counts = {}
        end_for_deleted_accounts(counts)
        assert not counts.get("failed")

    assert _status(old, shell, live) == ["cancelled", "cancelled", "active"]
    schedule.refresh_from_db()
    assert schedule.is_active is False
    assert AuditLog.objects.filter(action="pledge.cancelled").count() == 2


def test_erasing_one_space_ends_the_pledge_there_and_leaving_does_not():
    from apps.makerspaces.membership_erasure import approve, request_erasure
    from apps.makerspaces.membership_revocation import revoke_membership
    from tests.makerspaces.l4_helpers import features_on, member, space_with_manager

    space, manager = space_with_manager("repeat-erase")
    features_on(space, "erasure")
    erased, leaver, elsewhere = member("repeat-a", space), member("repeat-b", space), f.space()
    here, there, kept = _pledge(space, erased.user), _pledge(elsewhere, erased.user), _pledge(space, leaver.user)

    approve(manager, request_erasure(erased.user, erased))
    revoke_membership(manager, leaver)

    assert _status(here, there, kept) == ["cancelled", "active", "active"]
