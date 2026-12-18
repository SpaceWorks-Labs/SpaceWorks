"""Gate, success and every declared refusal for one round-5 command, in committed worlds.

Success pins exact persisted effects and audit. Independent service-built worlds
prove input, role, state and tenancy refusals. Problem reports stay actionable
with self-checkout off until their outstanding quarantine is settled.
"""
from django.core.cache import cache

from apps.audit.models import AuditLog
from tests.census.adapters.d09_crud import field_codes
from tests.census.audit_contract_census_D11 import assert_delta, audit_rows
from tests.census.completion_r5_effects_census_D11 import (
    assert_audit_meta, assert_effect, assert_footprint, stored,
)
from tests.census.completion_r5_worlds_census_D11 import arrange, build, send
from tests.census.completion_worlds_census_D11 import fresh_world
from tests.census.support_census_D10 import snapshot
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch


def prove_problem_report_gate(case):
    space, gate = case.world.space, case.command.gate
    original_modules = switch(space, "reports")
    original_features = switch(space, gate)
    try:
        success(case)
        before, audits = snapshot(authenticated_read=True), audit_rows()
        retained = stored(case)
        with no_domain_writes():
            response = send(case)
        assert response_pair(response) == (404, "feature_disabled"), getattr(response, "data", None)
        assert response.data["feature"] == gate
        assert snapshot(authenticated_read=True) == before
        assert_delta(audits, [])
        assert stored(case) == retained
    finally:
        switch(space, gate, original=original_features)
        switch(space, "reports", original=original_modules)
    assert stored(case) == retained


def success(case):
    cache.clear()
    before, audits = stored(case), audit_rows()
    response = send(case)
    assert response_pair(response) == (case.command.status, None), getattr(response, "data", None)
    expected = assert_effect(case, before, response)
    assert_footprint(case, before, stored(case))
    command = case.command
    assert [action for action, _type, _id in expected] == [*command.audits, *command.after_notices]
    assert_delta(audits, [*command.audits, *command.notices, *command.after_notices])
    prior = {row["id"] for row in audits}
    written = [row for row in AuditLog.objects.exclude(pk__in=prior).order_by("pk")
               if row.action not in case.command.notices]  # the worker's actor-less notice rows: pinned by the delta above
    assert [(row.action, row.actor_id, row.makerspace_id, row.target_type, row.target_id) for row in written] == [
        (action, case.world.actor.pk, case.world.space.pk, target_type, target_id)
        for action, target_type, target_id in expected]
    assert_audit_meta(case, written)


def refusal(operation, command, transport, kind):
    case = build(operation, command, fresh_world(transport), transport)
    client, expected = None, None
    if kind == "input":
        field, code = command.poison
        case.body = {**case.body, field: {}}
        expected = (400, None)
    else:
        status, code, client = arrange(case, kind)
        expected = (status, code)
    cache.clear()
    before, audits = snapshot(authenticated_read=True), audit_rows()
    with no_domain_writes():
        response = send(case, client=client)
    assert response_pair(response) == expected, (kind, getattr(response, "data", None))
    if kind == "input":
        assert field_codes(response.data) == {field: [code]}
    assert snapshot(authenticated_read=True) == before
    assert_delta(audits, [])


def prove(operation, command, world, transport):
    case = build(operation, command, world, transport)
    if command.gate:
        prove_problem_report_gate(case)
    else:
        success(case)
    for kind in command.refusals:
        refusal(operation, command, transport, kind)
