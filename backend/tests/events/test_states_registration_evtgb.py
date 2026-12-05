"""EVT-GAP-B states cells for the staff registration action routes (decisions 1123, 1150, 1168).

Each action is driven against a registration in EVERY status (pending_approval, registered, waitlisted, rejected,
cancelled, attended) on a published event that requires approval, asserting the exact HTTP status, the exact typed
code and the status the registration is left in. Observed in evtgb-2; the live paid paths are cited in the matrix from
test_collect_at_desk / test_registration_policy.
"""
import pytest
from django.urls import reverse

from apps.events.models import EventRegistration
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff
from tests.events.ticketing_helpers import open_event

pytestmark = pytest.mark.django_db
STATUSES = ("pending_approval", "registered", "waitlisted", "rejected", "cancelled", "attended")
TRANSITION = "invalid_transition"
OK = (200, None)
REFUSE = {"approve": "This registration cannot be approved.", "reject": "This registration cannot be rejected.",
          "cancel": "This registration cannot be cancelled.", "mark-attended": "This registration cannot be marked attended.",
          "correct-attendance": "Only attended registrations can be corrected.",
          "promote": "This registration cannot be promoted manually."}
ALLOWED = {  # action -> {status: status left behind}
    "approve": {"pending_approval": "registered"},
    "reject": {"pending_approval": "rejected", "waitlisted": "rejected"},
    "cancel": {"pending_approval": "cancelled", "registered": "cancelled", "waitlisted": "cancelled"},
    "mark-attended": {"registered": "attended"},
    "correct-attendance": {"attended": "registered"},
    "promote": {"waitlisted": "registered"},  # approval-required event: the waitlisted row is already approved and there is room
}


def _world(tag):
    space = l6_space(f"evtgb-reg-{tag}")
    return client_for(make_staff(space)), open_event(space, capacity=50, registration_requires_approval=True)


def _row(event, status, tag=""):
    return EventRegistration.objects.create(event=event, name="G", email=f"{status}{tag}@x.test", phone="1", status=status)


@pytest.mark.parametrize("action", sorted(ALLOWED))
def test_transition_action_in_every_registration_status(action):
    c, event = _world(action)
    for status in STATUSES:
        row = _row(event, status)
        response = c.post(reverse(f"admin-event-registration-{action}", args=[row.pk]), {}, format="json")
        row.refresh_from_db()
        if status in ALLOWED[action]:
            assert response.status_code == 200, (action, status, response.data)
            assert row.status == ALLOWED[action][status], (action, status)
        else:
            assert response.status_code == 409 and response.data == {"detail": REFUSE[action], "code": TRANSITION}, (action, status, response.data)
            assert row.status == status, (action, status)


def test_restore_refuses_every_status_and_a_member_less_cancellation():
    """The allowed restore (a member cancelled within five minutes) is proven in test_lane_b_restore; a guest row
    with no member account cannot be restored even right after cancelling: 403 membership_required."""
    c, event = _world("restore")
    for status in STATUSES:
        row = _row(event, status)
        response = c.post(reverse("admin-event-registration-restore", args=[row.pk]), {}, format="json")
        expected = "missing_provenance" if status == "cancelled" else "not_cancelled"
        assert (response.status_code, str(response.data["code"])) == (409, expected), (status, response.data)
        row.refresh_from_db()
        assert row.status == status
    live = _row(event, "registered", "-live")
    assert c.post(reverse("admin-event-registration-cancel", args=[live.pk]), {}, format="json").status_code == 200
    restored = c.post(reverse("admin-event-registration-restore", args=[live.pk]), {}, format="json")
    assert (restored.status_code, str(restored.data["code"])) == (403, "membership_required")
    live.refresh_from_db()
    assert live.status == "cancelled"


@pytest.mark.parametrize("action,body", [("collect-payment", {"method": "cash"}), ("pay-link", {})])
def test_money_actions_refuse_a_free_ticket_in_every_status(action, body):
    c, event = _world(action)
    for status in STATUSES:
        row = _row(event, status)
        response = c.post(reverse(f"admin-event-registration-{action}", args=[row.pk]), body, format="json")
        assert (response.status_code, str(response.data["code"])) == (409, "nothing_to_collect"), (status, response.data)
