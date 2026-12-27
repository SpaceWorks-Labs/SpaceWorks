"""Incident commands from every live state; decision 223(k), not the QR-only 607 rule."""
from itertools import product
from types import SimpleNamespace

import pytest
from django.core.cache import cache

from apps.audit.models import AuditLog
from apps.maintenance.incidents import services
from apps.maintenance.incidents.models import Incident, IncidentAction
from tests.accounts.account_factories import make_membership, make_staff
from tests.census.adapters.d10_completion_routes import (
    INCIDENT_METHODS, INCIDENT_OWNER, concrete_path, family_routes,
)
from tests.census.discovery_census_D10 import choices
from tests.census.support_census_D10 import snapshot
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for, response_pair, rolled_back

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_machines,
              pytest.mark.area_events, pytest.mark.area_bookings, pytest.mark.area_staff_admin]
# Independent policy: registry changes must be reviewed before changing this oracle.
EDGES = {
    "reported": {"triaged", "in_progress", "resolved", "closed"},
    "triaged": {"in_progress", "resolved", "closed"},
    "in_progress": {"resolved", "closed"}, "resolved": {"in_progress", "closed"}, "closed": set(),
}
ROUTES = family_routes(INCIDENT_OWNER)


@pytest.fixture(params=[False, True], ids=["browser", "native"])
def incident_world(request):
    space = live_space("d10-incident", MODULE_KEYS)
    actor = make_staff(space, username="d10-incident-manager")
    return SimpleNamespace(space=space, actor=actor, client=client_for(actor, space, request.param))


def seed(w, status="reported"):
    row = services.report(w.actor, w.space, title="D10 incident")
    if status != "reported":
        row = services.update(w.actor, row, status=status)
    assert row.status == status
    return row


def actions(offset):
    return list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[offset:])


def test_incident_registry_and_mounted_methods_have_exact_contracts():
    assert set(choices(Incident)) == set(EDGES)
    assert {str(key): set(map(str, value)) for key, value in services.TRANSITIONS.items()} == EDGES
    assert {(route.view_cls.__name__, route.method) for route in ROUTES} == INCIDENT_METHODS
    assert len({route.key for route in ROUTES}) == len(ROUTES)


@pytest.mark.parametrize("route", [r for r in ROUTES if r.view_cls.__name__ == "IncidentDetailView"
                                 and r.method == "PATCH"], ids=lambda r: r.key)
@pytest.mark.parametrize("source,target", list(product(choices(Incident), repeat=2)))
def test_incident_update_from_every_live_state(incident_world, route, source, target):
    w = incident_world
    row = seed(w, source)
    path = concrete_path(route, w.space, pk=row.pk)
    before, audits = snapshot(authenticated_read=True), AuditLog.objects.count()
    response = w.client.patch(path, {"status": target}, format="json")
    row.refresh_from_db()
    if source != target and target not in EDGES[source]:
        # Incident field validation keeps its decided 400/field-code body.
        assert response_pair(response) == (400, None)
        assert response.data == {"status": "This incident cannot move to that status."}
        assert response.data["status"].code == "invalid"
        assert snapshot(authenticated_read=True) == before
        assert actions(audits) == []
        return
    assert response_pair(response) == (200, None)
    assert (response.data["id"], response.data["status"], row.status) == (row.pk, target, target)
    if source == target:
        assert snapshot(authenticated_read=True) == before
        assert actions(audits) == []
        return
    assert row.triaged_by_id == w.actor.pk
    assert (row.closed_at is not None) is (target == "closed")
    assert actions(audits) == ["incident.status_changed", "incident.updated"]
    audit = AuditLog.objects.order_by("pk")[audits]
    assert (audit.actor_id, audit.makerspace_id, audit.target_id) == (w.actor.pk, w.space.pk, str(row.pk))
    assert (audit.meta["from_status"], audit.meta["to_status"]) == (source, target)
    after = snapshot(authenticated_read=True)
    replay = w.client.patch(path, {"status": target}, format="json")
    assert response_pair(replay) == (200, None)
    assert snapshot(authenticated_read=True) == after
    assert actions(audits) == ["incident.status_changed", "incident.updated"]


@pytest.mark.parametrize("route", [r for r in ROUTES if not (
    r.view_cls.__name__ == "IncidentDetailView" and r.method == "PATCH")], ids=lambda r: r.key)
def test_incident_other_commands_keep_exact_effects_in_every_state(incident_world, route):
    w = incident_world
    for state in choices(Incident):
        with rolled_back():
            row = seed(w, state)
            action = IncidentAction.objects.create(incident=row, description="D10 follow-up", created_by=w.actor)
            name = route.view_cls.__name__
            path = concrete_path(route, w.space, pk=action.pk if name == "IncidentActionDetailView" else row.pk)
            before, audits = snapshot(authenticated_read=True), AuditLog.objects.count()
            count, followups = Incident.objects.count(), IncidentAction.objects.count()
            if route.method == "GET":
                response = w.client.get(path)
                assert response_pair(response) == (200, None)
                if name == "IncidentDetailView":
                    assert (response.data["id"], response.data["status"]) == (row.pk, state)
                else:
                    assert set(response.data) == {"count", "next", "previous", "results"}
                    assert (response.data["count"], response.data["next"], response.data["previous"]) == (1, None, None)
                    assert [(r["id"], r["status"]) for r in response.data["results"]] == [(row.pk, state)]
                assert snapshot(authenticated_read=True) == before
                assert actions(audits) == []
                continue
            values = ({"done": True} if name == "IncidentActionDetailView" else
                      {"description": "D10 new follow-up"} if name == "IncidentActionListView" else
                      {"title": "D10 new incident"})
            if name == "MemberIncidentView":
                make_membership(w.actor, w.space)  # the member route takes members only
                before, audits = snapshot(authenticated_read=True), AuditLog.objects.count()
            response = getattr(w.client, route.method.lower())(path, values, format="json")
            expected_status = 200 if route.method == "PATCH" else 201
            assert response_pair(response) == (expected_status, None)
            row.refresh_from_db()
            assert row.status == state
            if name == "IncidentActionDetailView":
                action.refresh_from_db()
                assert (action.done_by_id, action.done_at is not None) == (w.actor.pk, True)
                expected_action = "incident.action_done"
            elif name == "IncidentActionListView":
                saved = IncidentAction.objects.get(pk=response.data["id"])
                assert (saved.incident_id, saved.created_by_id, saved.description) == (
                    row.pk, w.actor.pk, "D10 new follow-up")
                expected_action = "incident.action_added"
            else:
                saved = Incident.objects.get(pk=response.data["id"])
                assert (saved.makerspace_id, saved.reporter_id, saved.status, saved.title) == (
                    w.space.pk, w.actor.pk, "reported", "D10 new incident")
                expected_action = "incident.reported"
            assert Incident.objects.count() == count + int(name in {"IncidentListView", "MemberIncidentView"})
            assert IncidentAction.objects.count() == followups + int(name == "IncidentActionListView")
            assert actions(audits) == [expected_action]


@pytest.mark.parametrize("route", [r for r in ROUTES if r.view_cls.__name__ == "IncidentDetailView"], ids=lambda r: r.key)
def test_incident_disabled_and_foreign_state_is_refused_then_restored(incident_world, route):
    w = incident_world
    row = seed(w)
    path = concrete_path(route, w.space, pk=row.pk)
    original = list(w.space.enabled_features)
    w.space.enabled_features = [key for key in original if key != "safety.incidents"]
    w.space.save(update_fields=["enabled_features"])
    cache.clear()
    before = snapshot(authenticated_read=True)
    sender = lambda: (w.client.get(path) if route.method == "GET" else
                      w.client.patch(path, {"status": "triaged"}, format="json"))
    refused = sender()
    assert response_pair(refused) == (404, "feature_disabled")
    assert refused.data["feature"] == "safety.incidents"
    assert snapshot(authenticated_read=True) == before
    w.space.enabled_features = original
    w.space.save(update_fields=["enabled_features"])
    cache.clear()
    restored = sender()
    assert response_pair(restored) == (200, None)
    assert restored.data["id"] == row.pk
    foreign = live_space("d10-incident-foreign", MODULE_KEYS)
    outsider = make_staff(foreign, username="d10-incident-outsider")
    client = client_for(outsider, foreign, False)
    before = snapshot(authenticated_read=True)
    response = (client.get(path) if route.method == "GET" else
                client.patch(path, {"status": "closed"}, format="json"))
    assert response_pair(response) == (404, "not_found")
    assert snapshot(authenticated_read=True) == before
