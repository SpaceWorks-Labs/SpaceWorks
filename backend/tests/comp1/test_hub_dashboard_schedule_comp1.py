"""COMP-1 (decision 976): hub sources, dashboard counters and Schedule layers; scope and refusal included."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.machines.models import MachineDowntime, SupervisedSession
from apps.maintenance.incidents.models import Incident, IncidentAction
from apps.maintenance.models import WorkOrder
from apps.operations.dashboard_attention import build_attention
from apps.operations.requests_hub import SOURCES, available_sources
from apps.operations.schedule_comp1 import build_schedule_full
from apps.procurement.models import ToBuyItem
from tests.comp1.world import FEATURES, world
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db
KEYS = {"incident_triage", "to_buy_proposal", "work_order"}


def _keys(actor, space):
    return {source.key for source in available_sources(actor, space)} & KEYS


def _rows(actor, space, key):
    return next(s for s in SOURCES if s.key == key).queryset(actor, space, timezone.now())


def _seed(space, machine, sm):
    incident = Incident.objects.create(makerspace=space, title="Blade chipped", area="machines", machine=machine)
    ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Hex keys", created_by=sm)
    order = WorkOrder.objects.create(makerspace=space, subject_type="machine", machine=machine, title="Swap tube",
                                     assignee=sm, due_on=timezone.now().date() + timedelta(days=2))
    return incident, order


def test_the_space_manager_sees_incident_to_buy_and_work_order_rows_through_the_hub_route():
    space, _kind, machine, sm, _member = world("comp1-hub")
    incident, order = _seed(space, machine, sm)
    assert _keys(sm, space) == KEYS
    reply = authenticated_client(sm).get(reverse("operations-requests-hub", args=[space.pk]))
    assert reply.status_code == 200
    body = reply.json()
    assert KEYS <= {row["key"] for row in body["types"]}
    links = {row["type"]: row["link"] for row in body["results"]}
    assert links["incident_triage"] == {"tab": "incidents", "filters": {"id": str(incident.pk)}}
    assert links["work_order"]["filters"] == {"id": str(order.pk)}


def test_a_plain_member_sees_none_of_the_three_and_a_foreign_space_sees_no_rows():
    space, _kind, machine, sm, member = world("comp1-hub-refuse")
    _seed(space, machine, sm)
    assert _keys(member, space) == set()
    other, *_ = world("comp1-hub-other")
    assert not any(_rows(sm, other, key).exists() for key in _keys(sm, other))


def test_switches_hide_a_type_without_touching_the_others():
    space, _kind, machine, sm, _member = world(
        "comp1-hub-off", FEATURES - {"safety.incidents", "machines.tobuy", "inventory.tobuy"})
    _seed(space, machine, sm)
    assert _keys(sm, space) == {"work_order"}


def test_work_orders_follow_the_technicians_assignment_and_resolved_incidents_leave_the_queue():
    space, _kind, machine, sm, _member = world("comp1-hub-tech")
    tech = staff_account(space, "comp1-tech", "technician")
    incident, order = _seed(space, machine, sm)
    WorkOrder.objects.create(makerspace=space, subject_type="machine", machine=machine, title="Not mine", assignee=sm)
    WorkOrder.objects.filter(pk=order.pk).update(assignee=tech)
    assert {row.title for row in _rows(tech, space, "work_order")} == {"Swap tube"}
    Incident.objects.filter(pk=incident.pk).update(status="resolved")
    assert not _rows(sm, space, "incident_triage").exists()


def _item(actor, space, key):
    for area in build_attention(actor, space)["areas"]:
        for row in area["items"]:
            if row["key"] == key:
                return row


def test_dashboard_counts_to_buy_supervised_today_and_presence_here_now():
    space, _kind, machine, sm, member = world("comp1-dash")
    _seed(space, machine, sm)
    SupervisedSession.objects.create(makerspace=space, machine=machine, instructor=sm, opened_at=timezone.now())
    assert _item(sm, space, "to_buy_waiting")["count"] == 1
    assert _item(sm, space, "supervised_today")["count"] == 1
    assert _item(sm, space, "presence_here_now")["count"] == 0
    assert _item(sm, space, "to_buy_waiting")["link"]["tab"] == "tobuy"
    assert _item(member, space, "to_buy_waiting") is None and _item(member, space, "supervised_today") is None
    assert _item(member, space, "presence_here_now") is None


def test_dashboard_tiles_vanish_with_their_switches():
    space, _kind, machine, sm, _member = world(
        "comp1-dash-off", FEATURES - {"machines.supervised_sessions", "machines.tobuy", "inventory.tobuy"})
    assert _item(sm, space, "supervised_today") is None and _item(sm, space, "to_buy_waiting") is None


def test_schedule_lists_downtime_and_incident_followups_for_the_right_roles_only():
    space, _kind, machine, sm, member = world("comp1-sched")
    incident, _order = _seed(space, machine, sm)
    MachineDowntime.objects.create(makerspace=space, machine=machine, kind="maintenance",
                                   expected_back_at=timezone.now() + timedelta(days=1))
    IncidentAction.objects.create(incident=incident, description="Replace blade", due_date=timezone.now().date())
    payload = build_schedule_full(sm, space)
    assert {"downtime", "followups"} <= set(payload["layers"])
    by_layer = {row["layer"]: row for row in payload["entries"]}
    assert by_layer["downtime"]["title"] == "Down: Laser 1" and by_layer["downtime"]["link"]["tab"] == "machines"
    assert by_layer["followups"]["link"] == {"tab": "incidents", "filters": {"id": str(incident.pk)}}
    only = build_schedule_full(sm, space, layers=["followups"])
    assert {row["layer"] for row in only["entries"]} == {"followups"}
    nothing = build_schedule_full(member, space)
    assert not {"downtime", "followups"} & set(nothing["layers"])
    reply = authenticated_client(sm).get(reverse("operations-schedule", args=[space.pk]), {"layers": "downtime"})
    assert reply.status_code == 200 and {row["layer"] for row in reply.json()["entries"]} == {"downtime"}
