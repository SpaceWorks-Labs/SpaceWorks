"""Ordinary event registration decisions x model states and capacity branches."""
import pytest

from apps.audit.models import AuditLog
from apps.events import services_registration_state as decisions
from apps.events.exceptions import EventInvalidTransition
from apps.events.models import EventRegistration
from apps.hardware_requests.exceptions import workflow_exception_handler
from tests.accounts.account_factories import make_staff
from tests.census.discovery_census_D10 import choices
from tests.events.checkin_helpers import make_event, register
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.census.support_census_D10 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
RULES = {
    "approve_registration": ({"pending_approval"}, "registered", "event.registration_approved"),
    "reject_registration": ({"pending_approval", "waitlisted"}, "rejected", "event.registration_rejected"),
    "promote_registration": ({"waitlisted"}, "registered", "event.registration_promoted"),
    "reaccept_registration": ({"rejected"}, "registered", "event.registration_reaccepted"),
    "cancel_registration": ({"pending_approval", "registered", "waitlisted"}, "cancelled", "event.registration_cancelled"),
}


@pytest.mark.parametrize("operation", sorted(RULES))
def test_ordinary_registration_decisions_from_every_choice(operation):
    space = live_space("d10-events", MODULE_KEYS)
    actor = make_staff(space, username="d10-events-manager")
    # events.capacity.spots_left: zero is unlimited; the DB column is non-null.
    event = make_event(space, registration_requires_approval=True, capacity=0)
    row = register(event)
    allowed, destination, action = RULES[operation]
    for status in choices(EventRegistration):
        with rolled_back():
            EventRegistration.objects.filter(pk=row.pk).update(status=status, version=1)
            row.refresh_from_db()
            before, audits = snapshot(), AuditLog.objects.count()
            function = getattr(decisions, operation)
            if status not in allowed:
                with pytest.raises(EventInvalidTransition) as failure:
                    function(row, actor=actor)
                assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "invalid_transition")
                assert snapshot() == before
                assert AuditLog.objects.count() == audits
                continue
            result = function(row, actor=actor)
            saved = EventRegistration.objects.get(pk=row.pk)
            assert (result.pk, saved.status, saved.version) == (row.pk, destination, 2)
            assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [action]
            if destination == "cancelled":
                assert saved.status_before_cancel == status
                assert saved.cancelled_at is not None
            after = snapshot()
            with pytest.raises(EventInvalidTransition) as failure:
                function(saved, actor=actor)
            assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "invalid_transition")
            assert snapshot() == after


@pytest.mark.parametrize("operation", ["approve_registration", "reaccept_registration"])
def test_full_capacity_decisions_waitlist_instead_of_overbooking(operation):
    space = live_space("d10-events-capacity", MODULE_KEYS)
    actor = make_staff(space, username="d10-events-capacity-manager")
    event = make_event(space, registration_requires_approval=True, capacity=1)
    register(event, email="occupant@example.test")
    row = register(event, email="waiting@example.test",
                   status="pending_approval" if operation == "approve_registration" else "rejected")
    audits = AuditLog.objects.count()
    result = getattr(decisions, operation)(row, actor=actor)
    assert (result.pk, result.status, result.version) == (row.pk, "waitlisted", 2)
    assert event.registrations.filter(status="registered").count() == 1
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [RULES[operation][2]]
