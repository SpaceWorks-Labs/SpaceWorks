"""EVT-FINISH roles cells, part 2 (decisions 733, 1204, 1224): workshop machine unlink/replace and the machine-use cost and
event routes, on real objects. No session 401 `not_authenticated`; a space member with no standing on the object 404
`not_found`; a machine manager (staff standing, no events action) 403 `permission_denied`, except the machine-use event PUT where
the machine manager's own scope does not reach this member's session (404 `not_found`). A refusal writes nothing."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.events.models_machine_use import MachineEventCostApproval, MachineEventLink

pytestmark = pytest.mark.django_db(transaction=True)


DEFAULT = {"anon": (401, "not_authenticated"), "member": (404, "not_found"), "machine": (403, "permission_denied")}


def _probe(label, space, url, verb, body=None, expected=None):
    expected = expected or {}
    from tests.account_split.sweep_g2_helpers import staff_user
    actors = {"anon": None, "member": staff_user(space, "efin-r-member-" + label, staff_role="custom"),
              "machine": staff_user(space, "efin-r-machine-" + label, staff_role="machine_manager")}
    for who, user in actors.items():
        c = APIClient()
        if user is not None:
            c.force_authenticate(user)
        res = getattr(c, verb)(url, body or {}, format="json")
        assert (res.status_code, res.data["code"]) == expected.get(who, DEFAULT[who]), (label, who, res.data)


def test_workshop_machine_unlink_and_replace_refuse_a_visitor_a_member_and_a_machine_manager():
    from tests.events.test_event_workshop_machines import book, client_for, link, world
    maker, staff, member, event, _kinds, times = world("efin-wr")
    booking = book(times[0], member, event)
    link_id = link(client_for(staff), maker, event, booking.pk).data["link_id"]
    kw = {"makerspace_id": maker.pk, "event_id": event.pk, "link_id": link_id}
    _probe("ws-unlink", maker, reverse("admin-event-workshop-machine-link", kwargs=kw), "delete")
    _probe("ws-replace", maker, reverse("admin-event-workshop-machine-replacement", kwargs=kw), "post",
           {"expected_booking_id": booking.pk, "space_id": times[1].pk, "member_id": member.pk})


def test_machine_use_cost_and_event_refuse_a_visitor_a_member_and_a_machine_manager():
    from apps.events import machine_use_services as services
    from tests.events.test_machine_use_342 import features, finish, new_session, world
    w = world("efin-mur")
    features(w.space, {"charges.events"})
    session = new_session(w)
    services.manage(w.staff, session, w.event.pk)
    finish(session)
    link = MachineEventLink.objects.get()
    _probe("mu-cost", w.space, reverse("admin-event-machine-use-cost", kwargs={
        "makerspace_id": w.space.pk, "event_id": w.event.pk, "link_id": link.pk}), "post",
        {"decision": "approved", "note": "n"})
    assert not MachineEventCostApproval.objects.exists()
    _probe("mu-event", w.space, reverse("admin-machine-use-event", kwargs={
        "makerspace_id": w.space.pk, "kind": "session", "pk": session.pk}), "put", {"event_id": None}, {"machine": (404, "not_found")})
    assert MachineEventLink.objects.get().event_id == w.event.pk
