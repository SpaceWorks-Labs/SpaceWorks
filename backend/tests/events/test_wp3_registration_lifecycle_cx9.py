"""CX9 WP3 events cells C1/C2/C4/C6/C7: lifecycle and registration through real routes.

Decided outcomes (each cites its source, none is read off an observed response):
- capacity N admits N, the N+1th is waitlisted and a retry never adds a row (CLAUDE.md, public_api capacity contract);
- a second publish is 409 ``invalid_transition`` (``services_lifecycle.publish``);
- ``events`` off is a 404 before any write, and the retained rows come back on restore (module switch contract);
- a manager of another space has no standing and gets 404 with no write (decisions 481/494).
"""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import Event, EventRegistration
from tests.account_split.sweep_g2_helpers import staff_user
from tests.events.collab_helpers import client_for
from tests.events.test_admin_api import event_payload, make_event as draft_event, make_space
from tests.events.test_public_api import make_event, register_url, registration_payload
from tests.member_submission import active_member_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def _post(client, space, event):
    return client.post(register_url(space.slug, event), registration_payload(), format="json")


def test_c1_c4_capacity_maximum_admits_exactly_n_and_plus_one_waitlists_without_extra_rows():
    space = make_space("wp3-capacity")
    event = make_event(space, capacity=2)
    members = [active_member_client(space, f"wp3-cap-{n}") for n in range(3)]
    results = [_post(client, space, event) for _user, client in members]
    # The public register response names the caller's own registration (serializers_public.py, REG-TRIAGE-2).
    own = [EventRegistration.objects.get(event=event, member=user).pk for user, _client in members]
    assert [(r.status_code, r.data) for r in results] == [
        (201, {"status": EventRegistration.Status.REGISTERED, "registration_id": own[0]}),
        (201, {"status": EventRegistration.Status.REGISTERED, "registration_id": own[1]}),
        (201, {"status": EventRegistration.Status.WAITLISTED, "registration_id": own[2]}),
    ]
    assert EventRegistration.objects.filter(event=event, status="registered").count() == 2
    # Replay by the waitlisted person reports the existing state and creates nothing.
    rows = EventRegistration.objects.filter(event=event).count()
    again = _post(members[2][1], space, event)
    assert (again.status_code, again.data) == (201, {
        "status": EventRegistration.Status.WAITLISTED, "registration_id": own[2], "already_registered": True})
    assert EventRegistration.objects.filter(event=event).count() == rows == 3


def test_c2_c6_events_off_refuses_registration_before_any_write_and_restores_retained_rows():
    space = make_space("wp3-events-off")
    event = make_event(space, capacity=5)
    user, client = active_member_client(space, "wp3-off-member")
    assert _post(client, space, event).status_code == 201
    row = EventRegistration.objects.get(event=event, member=user)
    rows = list(EventRegistration.objects.order_by("pk").values())
    original = list(space.enabled_modules)
    space.enabled_modules = [key for key in original if key != "events"]
    space.save(update_fields=["enabled_modules"])
    _other, other_client = active_member_client(space, "wp3-off-other")
    # Snapshot after the second member exists: creating it writes setup audit rows, not the refused POST.
    audits = AuditLog.objects.count()
    refused = _post(other_client, space, event)
    assert refused.status_code == 404
    assert list(EventRegistration.objects.order_by("pk").values()) == rows
    assert AuditLog.objects.count() == audits
    space.enabled_modules = original
    space.save(update_fields=["enabled_modules"])
    restored = _post(client, space, event)
    assert (restored.status_code, restored.data) == (201, {
        "status": EventRegistration.Status.REGISTERED, "registration_id": row.pk, "already_registered": True})
    assert EventRegistration.objects.get(event=event, member=user).pk == row.pk
    assert EventRegistration.objects.filter(event=event).count() == 1


def test_c1_c6_publish_is_once_only_with_one_audit_and_forbidden_transition_is_typed():
    space = make_space("wp3-lifecycle")
    manager = staff_user(space, "wp3-life-manager", staff_role="space_manager")
    client = client_for(manager)
    created = client.post(reverse("admin-event-list-create", kwargs={"makerspace_id": space.pk}),
                          event_payload("Lifecycle"), format="json")
    assert created.status_code == 201 and created.data["status"] == Event.Status.DRAFT
    url = reverse("admin-event-publish", kwargs={"pk": created.data["id"]})
    assert client.post(url, {}, format="json").status_code == 200
    second = client.post(url, {}, format="json")
    assert (second.status_code, second.data["code"]) == (409, "invalid_transition")
    assert AuditLog.objects.filter(makerspace=space, action="event.published").count() == 1
    assert Event.objects.get(pk=created.data["id"]).status == Event.Status.PUBLISHED
    cancelled = client.post(reverse("admin-event-cancel", kwargs={"pk": created.data["id"]}), {}, format="json")
    assert cancelled.status_code == 200
    republish = client.post(url, {}, format="json")
    assert (republish.status_code, republish.data["code"]) == (409, "invalid_transition")
    assert AuditLog.objects.filter(makerspace=space, action="event.cancelled").count() == 1


@pytest.mark.parametrize("route", ["admin-event-publish", "admin-event-cancel", "admin-event-complete"])
def test_c7_manager_of_another_space_is_concealed_with_no_write(route):
    own, other = make_space("wp3-own"), make_space("wp3-other")
    event = draft_event(own)
    outsider = staff_user(other, "wp3-outsider-manager", staff_role="space_manager")
    audits = AuditLog.objects.count()
    response = client_for(outsider).post(reverse(route, kwargs={"pk": event.pk}), {}, format="json")
    assert response.status_code == 404
    event.refresh_from_db()
    assert event.status == Event.Status.DRAFT
    assert AuditLog.objects.count() == audits


@pytest.mark.parametrize("label", ["inventory_manager", "machine_manager", "handover"])
def test_c7_underprivileged_staff_cannot_publish_and_nothing_changes(label):
    space = make_space(f"wp3-role-{label}")
    event = draft_event(space)
    actor = staff_user(space, f"wp3-role-user-{label}", staff_role=label)
    audits = AuditLog.objects.count()
    response = client_for(actor).post(reverse("admin-event-publish", kwargs={"pk": event.pk}), {}, format="json")
    assert response.status_code == 403
    event.refresh_from_db()
    assert event.status == Event.Status.DRAFT and AuditLog.objects.count() == audits
