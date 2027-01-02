"""Persona-events F3 (decision 2142): a direct paid registration gets the pay window too. Needs PostgreSQL."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events import pay_window
from apps.events.models import EventRegistration
from apps.payments.models import Payment
from tests.events.collab_helpers import make_member
from tests.events.test_registration_cancel_api import register
from tests.parity_0120.e_b5.helpers import world

pytestmark = pytest.mark.django_db
SUBJECT = Payment.SubjectType.EVENT_REGISTRATION


def test_an_unpaid_direct_place_is_released_after_the_window(django_capture_on_commit_callbacks):
    space, event, _staff = world("pw-direct", "events.pay_window", capacity=1, amount="15")
    assert "events.orders" not in space.enabled_features  # plain registration mode (decision 2142)
    first = register(event, make_member(space, "pw-direct-a"))
    waiting = register(event, make_member(space, "pw-direct-b"))
    assert first.status == "registered" and waiting.status == "waitlisted"
    first.refresh_from_db()
    assert first.pay_by is not None  # opened on the direct registration itself, not only on promotion
    EventRegistration.objects.filter(pk=first.pk).update(pay_by=timezone.now() - timedelta(minutes=1))
    assert first.pk in pay_window.due(50)  # the scheduled sweep picks it up
    with django_capture_on_commit_callbacks(execute=True):
        assert pay_window.expire(first.pk) is True
    first.refresh_from_db()
    waiting.refresh_from_db()
    assert first.status == "cancelled"
    assert Payment.objects.get(subject_id=first.pk, subject_type=SUBJECT).status == "canceled"
    assert waiting.status == "registered"


def test_with_the_switch_off_a_direct_place_keeps_its_seat():
    space, event, _staff = world("pw-direct-off", capacity=1, amount="15")
    first = register(event, make_member(space, "pw-direct-off-a"))
    first.refresh_from_db()
    assert first.status == "registered" and first.pay_by is None
