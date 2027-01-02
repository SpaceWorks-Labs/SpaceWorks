"""Exact reviewer discovery includes event delegates and excludes applicant/foreign authority."""
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.notification_sources import source_eligible
from apps.event_reimbursements.queue_notices import enqueue_locked, work_count
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.events.manual_grant_fixture import create_manual_grant
from .helpers import submitted

pytestmark = pytest.mark.django_db(transaction=True)


def test_event_only_delegate_receives_work_but_applicant_and_foreign_reviewer_do_not(world, make_world, settings, monkeypatch):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    delegate = User.objects.create_user("notice-event-delegate", email="delegate@example.test", email_verified_at=timezone.now())
    grant = create_manual_grant(makerspace=world.space, event=world.event, user=delegate,
        permissions=["review_reimbursements"], granted_by=world.manager)
    create_manual_grant(makerspace=world.space, event=world.event, user=world.owner,
        permissions=["review_reimbursements"], granted_by=world.manager)
    other = make_world()
    claim, _, _ = submitted(world, monkeypatch)
    rows = NotificationEnvelope.objects.filter(source_kind="event.reimbursement.queue", event="reimbursement.claim_submitted",
                                               makerspace=world.space)
    assert set(rows.values_list("recipient_id", flat=True)) == {world.manager.pk, delegate.pk}
    assert rows.count() == 2
    assert work_count(world.programme.pk, "claim_submitted") == 1
    assert MakerspaceMembership.staff_tracks.filter(user=delegate).count() == 0
    assert source_eligible(rows.get(recipient=delegate)) is True
    grant.revoked_at = timezone.now()
    grant.save(update_fields=["revoked_at"])
    assert source_eligible(rows.get(recipient=delegate)) is False
    assert rows.filter(recipient_id__in=[other.manager.pk, world.owner.pk]).count() == 0


def test_changed_approver_requires_live_authority_and_next_revision_uses_replacement(world, settings, monkeypatch):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    claim, _, _ = submitted(world, monkeypatch)
    original = NotificationEnvelope.objects.get(source_kind="event.reimbursement.queue", event="reimbursement.claim_submitted",
                                                makerspace=world.space, recipient=world.manager)
    MakerspaceMembership.staff_tracks.filter(makerspace=world.space, user=world.manager).update(status="revoked")
    replacement = make_staff(world.space, username="notice-current-finance-manager")
    assert source_eligible(original) is False
    operation = uuid4()
    one = enqueue_locked(world.programme, operation_id=operation, kind="claim_submitted", claim=claim)
    two = enqueue_locked(world.programme, operation_id=operation, kind="claim_submitted", claim=claim)
    assert [row.recipient_id for row in one] == [replacement.pk]
    assert [row.pk for row in one] == [row.pk for row in two]
    assert source_eligible(one[0]) is True
