"""Real HTTP success/refusal runner with a complete, unfiltered audit delta."""
from copy import deepcopy

from django.core.cache import cache
from django.urls import resolve

from apps.audit.models import AuditLog
from tests.census.audit_contract_census_D11 import assert_delta, audit_rows
from tests.census.completion_effects_census_D11 import assert_effect, rows
from tests.census.completion_footprints_census_D11 import assert_footprint
from tests.census.completion_switches_census_D11 import prove_gates
from tests.census.completion_worlds_census_D11 import construct, refusal_state
from tests.census.generated_proofs_census_D11 import committed_send
from tests.census.support_census_D10 import snapshot
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes


class MissingActionConcealed(AssertionError):
    """Only a local missing-action 404 may satisfy the narrow D11-3 xfail."""


def success(case):
    cache.clear()
    before, audits = rows(), audit_rows()
    result = committed_send(case)
    assert response_pair(result) == (case.contract.status, None), getattr(result, "data", None)
    target_type, target_id = assert_effect(case, before, result)
    assert_footprint(case, before, rows())
    expected = [(case.contract.action, case.world.actor.pk, case.world.space.pk, target_type, target_id)]
    if case.contract.action == "inventory.asset_retired":
        qr = case.world.objects["asset_qr"]
        expected.insert(0, ("qr.revoked", case.world.actor.pk, case.world.space.pk, "boxes.qrcode", str(qr.pk)))
    assert_delta(audits, [action for action, *_ in expected])
    prior = {row["id"] for row in audits}
    assert list(AuditLog.objects.exclude(pk__in=prior).order_by("pk").values_list(
        "action", "actor_id", "makerspace_id", "target_type", "target_id")) == expected


def prove(operation, contract, world, transport):
    case = construct(operation, contract, world, transport)
    case.transport = transport
    match = resolve(case.prepared.url)
    assert (match.view_name, match.func) == (operation.name, operation.callback)
    prove_gates(case)
    # A refused command alone cannot certify a case. Positive effects and audit
    # must pass first, including on the sole source-pinned refusal defect.
    success(case)
    # A committed success must not become the refusal's fixture. Build the
    # second subject through the same real services, with no outer transaction.
    from tests.census.completion_worlds_census_D11 import fresh_world
    case = construct(operation, contract, fresh_world(transport), transport)
    case.transport = transport
    expected = None
    if contract.poison:
        original = deepcopy(case.prepared.body)
        case.prepared.body = {**original, contract.poison: {}}
        expected_codes = {contract.poison: [contract.code]}
    else:
        expected = refusal_state(case)
    cache.clear()
    before, audits = snapshot(authenticated_read=True), audit_rows()
    with no_domain_writes():
        result = committed_send(case)
    assert snapshot(authenticated_read=True) == before
    assert_delta(audits, [])
    if contract.poison:
        from tests.census.adapters.d09_crud import field_codes
        assert response_pair(result) == (400, None), getattr(result, "data", None)
        assert field_codes(result.data) == expected_codes
    else:
        if (contract.owner == "apps.operations.views_qr_batches.AssetQrView"
                and response_pair(result) == (404, "not_found")):
            raise MissingActionConcealed("Decision 593: local staff without MANAGE_QR require 403 permission_denied")
        assert response_pair(result) == expected, getattr(result, "data", None)
