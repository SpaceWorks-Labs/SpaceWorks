"""GAP-MACH3 (decisions 1150/1169): the live and closed state of the incident register routes.

A closed incident is final for status (the typed 400 on `status`); follow-up actions stay addable and markable
after close (owner question in the report: they are audited, never hidden). The register being switched off is the
closed state of the two collection POSTs, proven by `test_incident_conditions_244.py`.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.maintenance.incidents import services
from apps.maintenance.incidents.models import Incident, IncidentAction
from tests.maintenance.test_incident_register_l3a import _world

pytestmark = pytest.mark.django_db


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _incident(w, *statuses):
    row = services.report(w.member, w.space, title="Burn", machine=w.machine)
    for status in statuses:
        row = services.update(w.head, row, status=status)
    return row


def _count(action, incident):
    return AuditLog.objects.filter(action=action, target_id=str(incident.pk)).count()


def test_patch_moves_a_live_incident_and_a_closed_one_is_the_typed_400_on_status():
    w = _world("gmach3-inc-patch")
    live = _incident(w)
    url = reverse("admin-incident-detail", args=[live.pk])
    moved = _client(w.head).patch(url, {"status": "triaged"}, format="json")
    assert moved.status_code == 200 and moved.data["status"] == "triaged"
    assert _count("incident.status_changed", live) == 1
    closed = _incident(w, "resolved", "closed")
    closed_url = reverse("admin-incident-detail", args=[closed.pk])
    refused = _client(w.head).patch(closed_url, {"status": "triaged"}, format="json")
    assert refused.status_code == 400 and list(refused.data) == ["status"]
    after = Incident.objects.get(pk=closed.pk)
    assert (after.status, after.closed_at) == ("closed", closed.closed_at)
    assert _count("incident.status_changed", closed) == 2  # resolved, closed: the refused move wrote nothing


def test_an_action_is_added_to_a_live_incident_and_may_still_be_added_after_close_with_one_audit_each():
    w = _world("gmach3-inc-action")
    live, closed = _incident(w), _incident(w, "resolved", "closed")
    for incident in (live, closed):
        response = _client(w.head).post(reverse("admin-incident-actions", args=[incident.pk]),
                                        {"description": "Replace guard"}, format="json")
        assert response.status_code == 201 and response.data["description"] == "Replace guard"
        assert IncidentAction.objects.filter(incident=incident).count() == 1
    assert AuditLog.objects.filter(action="incident.action_added").count() == 2
    assert Incident.objects.get(pk=closed.pk).status == "closed"


def test_an_action_is_marked_done_and_undone_on_live_and_closed_incidents_idempotently():
    w = _world("gmach3-inc-done")
    for incident in (_incident(w), _incident(w, "resolved", "closed")):
        action = services.add_action(w.head, incident, description="Replace guard")
        url = reverse("admin-incident-action-detail", args=[action.pk])
        for _ in range(2):
            done = _client(w.head).patch(url, {"done": True}, format="json")
            assert done.status_code == 200 and done.data["done_at"] is not None
        assert IncidentAction.objects.get(pk=action.pk).done_by_id == w.head.pk
        undone = _client(w.head).patch(url, {"done": False}, format="json")
        assert undone.status_code == 200 and undone.data["done_at"] is None
        assert IncidentAction.objects.get(pk=action.pk).done_by_id is None
    assert Incident.objects.filter(status="closed").count() == 1


def test_an_unknown_incident_or_action_is_the_same_404_as_another_spaces():
    w, other = _world("gmach3-inc-404a"), _world("gmach3-inc-404b")
    foreign = _incident(other)
    foreign_action = services.add_action(other.head, foreign, description="Elsewhere")
    client = _client(w.head)
    for name, args, method, body in (
            ("admin-incident-detail", [foreign.pk], "patch", {"status": "triaged"}),
            ("admin-incident-actions", [foreign.pk], "post", {"description": "x"}),
            ("admin-incident-action-detail", [foreign_action.pk], "patch", {"done": True}),
            ("admin-incident-detail", [999999], "patch", {"status": "triaged"})):
        response = getattr(client, method)(reverse(name, args=args), body, format="json")
        assert response.status_code == 404, (name, response.data)
    assert Incident.objects.get(pk=foreign.pk).status == "reported"
    assert IncidentAction.objects.get(pk=foreign_action.pk).done_at is None
