"""Item 4 (EVT-NOTIFY-2): a sender who lost event standing is a refusal for the worker, not a crash.

Decision 1204: a caller with no staff standing gets the same 404 a missing id gets. The two integrations
workers (`broadcast_batch`, `delivery prepare`) only caught DRF `APIException`, so the Django `Http404` from
`event_authority.require` escaped the worker instead of cancelling/skipping.
"""
import pytest
from django.utils import timezone

from apps.events.services_broadcasts import change, compose
from apps.integrations.broadcasts_worker import broadcast_batch
from tests.events.lane_d_helpers import fixture
from tests.events.manual_grant_fixture import create_manual_grant
from tests.events.ticketing_helpers import account

pytestmark = pytest.mark.django_db


def test_batch_worker_cancels_when_the_sender_lost_standing(monkeypatch):
    space, actor, user, event, registration = fixture(monkeypatch)
    sender = account("en2-batch-sender")
    grant = create_manual_grant(makerspace=space, event=event, user=sender, granted_by=actor,
                                permissions=["manage_registrations"])
    campaign = compose(event, sender, subject="Hi", body="Hi", statuses=["registered"])
    change(campaign, sender, "queue")
    grant.revoked_at = timezone.now()
    grant.save()
    broadcast_batch("event_broadcast", campaign.pk)
    campaign.refresh_from_db()
    assert campaign.status == "cancelled"
    assert not campaign.deliveries.exists()
