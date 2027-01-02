"""B01 r2 F10: the lapsed offer is expired even though the waiter cannot be promoted."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.events.hackathons import admission_promotion
from apps.events.hackathons.admission_maintenance import expire_due
from apps.events.hackathons.admission_models import HackathonApplication
from tests.events.programme.admission.test_support import submitted, world  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_expiry_commits_when_the_whole_event_is_refused(world, monkeypatch):
    lapsed = submitted(world, state="offered")
    submitted(world, member=world.other, state="waitlisted")
    HackathonApplication.objects.filter(pk=lapsed.pk).update(rsvp_due_at=timezone.now() - timedelta(hours=1))

    def refuse(ctx, decision, **kwargs):
        raise ValidationError({"registration_audience": ["Enable this event audience feature first."]})

    monkeypatch.setattr(admission_promotion, "release_decision_locked", refuse)
    assert expire_due(event_id=world.event.pk) == 1
    lapsed.refresh_from_db()
    assert lapsed.state == "expired"
