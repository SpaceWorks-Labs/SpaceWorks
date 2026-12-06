"""Resolver census of concurrent identity writes on separate production DB connections."""
import pytest
from django.db import connection

from apps.boxes.models import QrCode, QrScanEvent
from tests.inventory.qr_census_support_cx9_wp1r3c import (
    actions, audit_cursor, operations, peer_client, qr_request, rows, world,
)
from tests.limits_0120.concurrency_helpers_cx7 import race_posts

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_qr_management, pytest.mark.area_scanner]
# Box aliases already race through both actual HTTP creators in CX7. Label printing
# is a pure read, proven by the replay census's complete before/after snapshot.
RACED = tuple(op for op in operations("qr") if op[0] not in {"qr-boxes", "qr-containers", "qr-print"})


def test_every_stateful_qr_operation_has_a_race_case_or_existing_box_race_proof():
    assert set(RACED) | {("qr-boxes", "POST"), ("qr-containers", "POST"), ("qr-print", "GET")} == set(operations("qr"))


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", RACED)
def test_parallel_replays_have_exact_identity_scan_and_audit_cardinalities(native, operation):
    assert connection.vendor == "postgresql", "The race proof needs the production row-lock implementation"
    space, actor, client, product, target, qr = world(native)
    method, url, body = qr_request(operation, space, product, target, qr)
    assert method == "POST"
    peer = peer_client(client)
    cursor, before = audit_cursor(), rows()
    results = race_posts([client, peer], url, [body, body])
    name = operation[0]
    statuses = {"qr-tools": [201, 201], "qr-external-assign": [200, 201], "qr-resolve": [200, 200],
                "qr-scan": [201, 201], "qr-revoke": [200, 400], "qr-rebind-target": [200, 200]}
    assert sorted(status for status, _ in results) == statuses[name]
    for status, data in results:
        if status == 400:
            assert data == ["QR code is already revoked."]
        else:
            assert "code" not in data
    expected = {"qr-tools": ["qr.tool_created", "qr.tool_reused"],
        "qr-external-assign": ["qr.external_assigned"], "qr-resolve": ["qr.scanned", "qr.scanned"],
        "qr-scan": ["qr.scanned", "qr.scanned"], "qr-revoke": ["qr.revoked"],
        "qr-rebind-target": ["qr.rebound", "qr.rebound"]}
    assert sorted(actions(cursor)) == sorted(expected[name])
    if name in {"qr-tools", "qr-external-assign"}:
        assert QrCode.objects.filter(target_type="product", target_id=target.pk).count() == 1
    contexts = {"qr-resolve": "scanner_lookup", "qr-scan": "inventory_check", "qr-rebind-target": "reassignment"}
    assert list(QrScanEvent.objects.filter(qr_code=qr).order_by("pk").values_list("actor_id", "context")) == (
        [(actor.pk, contexts[name])] * 2 if name in contexts else [])
    assert rows()["inventory.InventoryProduct"] == before["inventory.InventoryProduct"]
