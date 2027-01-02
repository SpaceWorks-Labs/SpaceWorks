"""D15 (decision 626): cancelling an event tells each active contributor `role.event_cancelled` once; a refused cancel none."""
import pytest

from apps.events import services
from apps.events.contributions.models_roles import EventRoleAssignment
from apps.events.exceptions import EventInvalidTransition
from apps.integrations.models_contract import NotificationEnvelope
from .g2a_support import canonical_world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_notifications]


def receipts(event):
    ids = [str(pk) for pk in EventRoleAssignment.objects.filter(event=event).values_list("pk", flat=True)]
    return sorted(NotificationEnvelope.objects.filter(source_kind="events.role_assignment", event="role.event_cancelled",
        source_id__in=ids).values_list("event", "recipient_id"))


def test_event_cancellation_notifies_each_active_contributor_once_and_a_second_cancel_none(canonical_world, settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    w = canonical_world
    EventRoleAssignment.objects.create(event=w.event, makerspace=w.space, member=w.owner, role="volunteer", state="applied")
    EventRoleAssignment.objects.create(event=w.event, makerspace=w.space, member=w.other, role="volunteer", state="withdrawn")
    assert receipts(w.event) == []
    services.cancel(w.event, actor=w.manager)
    assert receipts(w.event) == [("role.event_cancelled", w.owner.pk)]  # the already-withdrawn contributor is not told
    with pytest.raises(EventInvalidTransition):
        services.cancel(w.event, actor=w.manager)
    assert receipts(w.event) == [("role.event_cancelled", w.owner.pk)]
