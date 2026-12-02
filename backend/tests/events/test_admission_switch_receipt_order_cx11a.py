"""Decision 517: refuse before attempting any domain DML, even a receipt insert."""
from uuid import uuid4

import pytest
from django.apps import apps
from django.urls import reverse

from apps.events.hackathons import admission_stage_assign, admission_stages, team_lifecycle, team_moderation
from apps.events.hackathons.admission_errors import ProgrammeError
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("action", ["rename", "move_member", "delete", "restore", "transfer_leadership",
                                  "remove_member", "leave", "create_stage", "update_stage", "panel", "assign"])
def test_command_switch_off_never_attempts_a_receipt_or_other_domain_write(action):
    space, _, _, rows = world(False)
    staff, leader, event = rows["role"].member, rows["team"].leader, rows["event"]
    data = {"operation_id": uuid4(), "expected_version": 1, "name": "Renamed", "reviewer_ids": [],
            "member_id": leader.pk, "to_team_id": rows["team"].pk, "new_leader_id": staff.pk,
            "cancel_registration": True}
    if action in {"create_stage", "update_stage", "panel", "assign"}:
        key = "events.application_stages"
        function = {"create_stage": admission_stages.create, "update_stage": admission_stages.update,
                    "panel": admission_stages.set_panel, "assign": admission_stage_assign.apply}[action]
        arguments = {"event_id": event.pk, "actor": staff, "data": data}
        if action != "create_stage":
            arguments["stage_id"] = rows["admission_stage"].pk
    else:
        key = "events.team_moderation"
        function = getattr(team_moderation if action in {"rename", "move_member", "delete", "restore"}
                           else team_lifecycle, action)
        arguments = {"event_id": event.pk, "team_id": rows["team"].pk,
                     "actor": staff if function.__module__ == team_moderation.__name__ else leader, "data": data}
    disable(space, key)
    before = domain_snapshot()
    with no_writes(), pytest.raises(ProgrammeError) as error:
        function(**arguments)
    assert (error.value.status_code, error.value.detail["code"]) == (404, "not_found")
    assert domain_snapshot() == before


@pytest.mark.parametrize("native", [False, True])
def test_rename_switch_restores_a_real_command_and_preserves_idempotency(native):
    space, client, _, rows = world(native)
    operation = str(uuid4())
    body = {"operation_id": operation, "expected_version": 1, "name": "Renamed"}
    url = reverse("events-programme-admin-team-rename", kwargs={"pk": rows["event"].pk, "team_id": rows["team"].pk})
    first = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=operation)
    assert (first.status_code, first.data.get("code")) == (200, None), first.data
    receipt = apps.get_model("events", "EventCommandReceipt")
    stored = receipt.objects.filter(operation_uuid=operation).values().get()
    team = type(rows["team"]).objects.get(pk=rows["team"].pk)
    assert (team.name, team.version) == ("Renamed", 2)
    assert apps.get_model("audit", "AuditLog").objects.filter(
        makerspace=space, action="event.hackathon.team_renamed_by_staff", target_id=str(team.pk)).count() == 1
    field, original = disable(space, "events.team_moderation")
    before = domain_snapshot()
    from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
    with no_domain_writes():
        refused = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=operation)
    assert (refused.status_code, refused.data["code"]) == (404, "not_found")
    assert domain_snapshot() == before
    restore(space, field, original)
    replay = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY=operation)
    assert (replay.status_code, replay.data.get("code")) == (200, None)
    assert receipt.objects.filter(operation_uuid=operation).values().get() == stored
    assert domain_snapshot() == before
    with no_domain_writes():
        conflict = client.post(url, {**body, "name": "Different input"}, format="json", HTTP_IDEMPOTENCY_KEY=operation)
    assert (conflict.status_code, conflict.data["code"]) == (409, "idempotency_conflict")
    assert domain_snapshot() == before


@pytest.mark.parametrize("owner", [False, True])
@pytest.mark.parametrize("configuration", [False, True])
@pytest.mark.parametrize("key", ["events", "admission"])
def test_base_command_switches_refuse_before_preparation_configuration_and_receipt_dml(key, configuration, owner):
    from rest_framework.exceptions import APIException
    from apps.events.hackathons.admission_transactions import command
    space, _, _, rows = world(False)
    if key == "events":
        disable(space, "events")
    else:
        disable(space, "events.hackathons")
        disable(space, "events.applications")
    before = domain_snapshot()
    actor = rows["team"].leader if owner else rows["role"].member
    with no_writes(), pytest.raises(APIException) as error:
        with command(event_id=rows["event"].pk, actor=actor, data={"operation_id": uuid4()},
                     action="test.off", owner=owner, configuration=configuration):
            pytest.fail("An off command must never yield a writable context")
    assert (error.value.status_code, error.value.detail["code"]) == (404, "module_disabled" if key == "events" else "not_found")
    assert domain_snapshot() == before
