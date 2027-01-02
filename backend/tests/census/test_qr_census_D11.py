"""Every mounted non-safe QR method: exact success actions and refused silence."""
import pytest
from django.db import connection

from apps.audit.models import AuditLog
from apps.audit.presentation_catalog import PRESENTATION_CATALOG
from apps.boxes.models import Box, QrCode, QrScanEvent
from tests.events.conftest import event_test_host  # noqa: F401
from tests.inventory.qr_census_support_cx9_wp1r3c import operations, qr_request, rows, world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.operations.route_support_cx11b_g4 import send

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_qr_management, pytest.mark.area_scanner]

EXPECTED = {
    ("qr-boxes", "POST"): (201, "qr.box_created"),
    ("qr-containers", "POST"): (201, "qr.box_created"),
    ("qr-tools", "POST"): (201, "qr.tool_created"),
    ("qr-external-assign", "POST"): (201, "qr.external_assigned"),
    ("qr-resolve", "POST"): (200, "qr.scanned"),
    ("qr-scan", "POST"): (201, "qr.scanned"),
    ("qr-revoke", "POST"): (200, "qr.revoked"),
    ("qr-rebind-target", "POST"): (200, "qr.rebound"),
}


class MissingScanAudit(AssertionError):
    """Only the known missing-audit mismatch may satisfy CENSUS-D11-1."""


def live():
    return tuple(op for op in operations("qr") if op[1] != "GET")


def test_every_live_qr_write_has_an_exact_audit_case():
    assert set(live()) == set(EXPECTED)


def success_cases():
    return [pytest.param(op, id=":".join(op)) for op in EXPECTED]


@pytest.mark.parametrize("operation", success_cases())
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_success_has_exactly_the_catalogued_action(operation, native):
    space, actor, client, product, target, qr = world(native)
    method, url, body = qr_request(operation, space, product, target, qr)
    ids = set(AuditLog.objects.values_list("pk", flat=True))
    assert connection.get_autocommit() and not connection.in_atomic_block, "D11 HTTP needs committed setup (613)"
    response = send(client, method, url, body)
    status, action = EXPECTED[operation]
    assert response_pair(response) == (status, None), getattr(response, "data", None)
    # Assert the domain effect before the known missing-audit assertion.
    name = operation[0]
    if name in {"qr-resolve", "qr-scan"}:
        scan = QrScanEvent.objects.get(qr_code=qr)
        assert (scan.actor_id, scan.makerspace_id, scan.context) == (
            actor.pk, space.pk, "scanner_lookup" if name == "qr-resolve" else "inventory_check")
    elif name in {"qr-boxes", "qr-containers"}:
        assert Box.objects.filter(makerspace=space, label=body["label"]).count() == 1
    elif name in {"qr-tools", "qr-external-assign"}:
        assert QrCode.objects.filter(makerspace=space, target_id=target.pk, status="active").count() == 1
    else:
        qr.refresh_from_db()
        assert (qr.status, qr.target_id) == (
            ("revoked", product.pk) if name == "qr-revoke" else ("active", target.pk))
    assert action in PRESENTATION_CATALOG
    emitted = AuditLog.objects.exclude(pk__in=ids).order_by("pk")
    actual = list(emitted.values_list("action", flat=True))
    if name == "qr-resolve" and actual == []:
        raise MissingScanAudit(f"Expected exactly {[action]!r}; persisted scan {scan.pk} has no audit")
    assert actual == [action]
    entry = emitted.get()
    assert (entry.actor_id, entry.makerspace_id) == (actor.pk, space.pk)


@pytest.mark.parametrize("operation", list(EXPECTED), ids=lambda op: ":".join(op))
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_refused_call_writes_no_audit_or_domain_row(operation, native):
    space, actor, client, product, target, qr = world(native)
    method, url, body = qr_request(operation, space, product, target, qr)
    actor.access_status = "restricted"
    actor.save(update_fields=["access_status"])
    before = rows()
    assert connection.get_autocommit() and not connection.in_atomic_block, "D11 HTTP needs committed setup (613)"
    response = send(client, method, url, body)
    assert response_pair(response) == (
        (401, "account_restricted") if native else (403, "permission_denied"))
    assert rows() == before
