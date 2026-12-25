"""Census of scanner target/source/context enums and immutable history operations."""
import pytest
from django.db import DatabaseError, connection, transaction
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import Box, BoxScan, QrCode, QrScanEvent
from apps.boxes.serializers import QrScanSerializer
from apps.inventory.models import InventoryAsset
from tests.inventory.qr_census_support_cx9_wp1r3c import (
    actions, audit_cursor, operations, rows, world,
)
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send

pytestmark = [pytest.mark.django_db, pytest.mark.area_scanner, pytest.mark.area_qr_management]
SCANS = tuple(op for op in operations("qr") if op[0] in {"qr-scan", "qr-resolve"})
IDENTITY_PATHS = tuple(op for op in operations("qr") if op[0] in {
    "qr-scan", "qr-resolve", "qr-print", "qr-revoke", "qr-rebind-target"})


def test_scanner_context_and_target_censuses_have_no_unreviewed_enum_members():
    assert set(SCANS) == {("qr-scan", "POST"), ("qr-resolve", "POST")}
    assert set(QrCode.TargetType.values) == {"product", "asset", "box", "member_card"}
    assert set(QrCode.Source.values) == {"spaceworks", "external"}
    assert set(QrScanSerializer().fields["context"].choices) == {"issue", "return", "inventory_check"}


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", SCANS)
@pytest.mark.parametrize("target_type", QrCode.TargetType.values)
@pytest.mark.parametrize("source", QrCode.Source.values)
def test_all_scanner_targets_and_label_sources_have_exact_scan_and_identity_effects(native, operation, target_type, source):
    space, actor, client, product, _, original = world(native)
    if target_type == "product":
        qr = original
    else:
        target_id = product.pk
        if target_type == "box":
            target_id = Box.objects.create(makerspace=space, label="Box Ω", is_active=False).pk
        elif target_type == "asset":
            target_id = InventoryAsset.objects.create(makerspace=space, product=product,
                asset_tag="Unit Ω", status="retired").pk
        qr = QrCode.objects.create(makerspace=space, target_type=target_type, target_id=target_id)
    if source == "external":
        qr.source, qr.external_value = source, "Legacy-Ω-64"
        qr.save(update_fields=["source", "external_value"])
    body = {"makerspace_id": space.pk, "payload": qr.external_value or qr.payload, "context": "inventory_check"}
    before, cursor = rows(), audit_cursor()
    session = dict(client.session)
    for attempt in range(2):
        if target_type == "member_card":
            with no_domain_writes():
                response = send(client, operation[1], reverse(operation[0]), body)
            assert response_pair(response) == (404, "not_found")
            assert rows() == before
        else:
            response = send(client, operation[1], reverse(operation[0]), body)
            assert response_pair(response) == (201 if operation[0] == "qr-scan" else 200, None)
            assert (response.data["qr"]["id"], response.data["target"]["id"]) == (qr.pk, qr.target_id)
            context = "inventory_check" if operation[0] == "qr-scan" else "scanner_lookup"
            assert list(QrScanEvent.objects.filter(qr_code=qr).order_by("pk").values_list(
                "makerspace_id", "actor_id", "context")) == [(space.pk, actor.pk, context)] * (attempt + 1)
            assert actions(cursor) == ["qr.scanned"] * (attempt + 1)  # decision 638: resolve audits with its scan row
            # Exact accountability entry per attempt: actor, space, the QR as target, and the scan row it points at.
            scans = list(QrScanEvent.objects.filter(qr_code=qr).order_by("pk"))
            entries = list(AuditLog.objects.filter(pk__gt=cursor).order_by("pk"))
            assert [(e.actor_id, e.makerspace_id, e.target_type, e.target_id, e.meta) for e in entries] == [
                (actor.pk, space.pk, "boxes.qrcode", str(qr.pk), {"context": context, "scan_id": s.pk})
                for s in scans]
            assert rows()["inventory.InventoryProduct"] == before["inventory.InventoryProduct"]
            assert rows()["boxes.QrCode"] == before["boxes.QrCode"]
    assert dict(client.session) == session


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", IDENTITY_PATHS)
def test_every_generic_identity_operation_hides_member_cards_without_signing_anyone_in(native, operation):
    space, _, client, product, target, _ = world(native)
    card = QrCode.objects.create(makerspace=space, target_type="member_card", target_id=product.pk)
    name, method = operation
    body = {"makerspace_id": space.pk, "payload": card.payload, "context": "issue",
            "target_type": "product", "target_id": target.pk}
    url = reverse(name, kwargs={"pk": card.pk} if name not in {"qr-resolve", "qr-scan"} else {})
    before, session = rows(), dict(client.session)
    with no_domain_writes():
        response = send(client, method, url, body)
    assert response_pair(response) == (404, "not_found")
    assert rows() == before
    assert dict(client.session) == session


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("context", QrScanEvent.Context.values)
def test_all_registered_scan_contexts_are_either_public_commands_or_exact_choice_refusals(native, context):
    space, actor, client, _, _, qr = world(native)
    before, cursor = rows(), audit_cursor()
    session = dict(client.session)
    response = send(client, "POST", reverse("qr-scan"), {
        "makerspace_id": space.pk, "payload": qr.payload, "context": context})
    if context in {"issue", "return", "inventory_check"}:
        assert response_pair(response) == (201, None)
        scan = QrScanEvent.objects.get(pk=response.data["scan_id"])
        assert (scan.context, scan.actor_id, scan.qr_code_id) == (context, actor.pk, qr.pk)
        assert actions(cursor) == ["qr.scanned"]
    else:
        assert response_pair(response) == (400, None)
        assert set(response.data) == {"context"}
        assert [error.code for error in response.data["context"]] == ["invalid_choice"]
        assert rows() == before
    assert dict(client.session) == session


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", SCANS)
@pytest.mark.parametrize("payload", ["unknown", "x" * 10000, "Ω\u200b<script>", "abc\x00def"])
def test_unknown_oversized_and_hostile_labels_are_exact_not_found(native, operation, payload):
    space, _, client, _, _, _ = world(native)
    before = rows()
    with no_domain_writes():
        response = send(client, operation[1], reverse(operation[0]), {
            "makerspace_id": space.pk, "payload": payload, "context": "issue"})
    # DRF rejects NUL at the serializer; other opaque unknown values are concealed.
    if len(payload) > 2048:  # decisions 696/700: QrScanSerializer/QrResolveSerializer payload max_length=2048
        assert response_pair(response) == (400, None)
        assert set(response.data) == {"payload"}
        assert [error.code for error in response.data["payload"]] == ["max_length"]
    elif "\x00" in payload:
        assert response_pair(response) == (400, None)
        assert set(response.data) == {"payload"}
        assert [error.code for error in response.data["payload"]] == ["null_characters_not_allowed"]
    else:
        assert response_pair(response) == (404, "not_found")
    assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", SCANS)
@pytest.mark.parametrize("status", QrCode.Status.values)
def test_scan_status_census_never_records_a_revoked_label(native, operation, status):
    space, _, client, _, _, qr = world(native)
    qr.status = status
    qr.save(update_fields=["status"])
    before = rows()
    response = send(client, operation[1], reverse(operation[0]), {
        "makerspace_id": space.pk, "payload": qr.payload, "context": "return"})
    assert response_pair(response) == ((404, "qr_revoked") if status == "revoked" else (
        201 if operation[0] == "qr-scan" else 200, None))
    if status == "revoked":
        assert rows() == before


@pytest.mark.parametrize("model", [BoxScan, QrScanEvent])
@pytest.mark.parametrize("mutation", ["save", "delete", "update", "queryset_delete"])
def test_every_scan_history_model_and_mutator_preserves_the_original_row(model, mutation):
    space, actor, _, _, _, qr = world(False)
    if model is BoxScan:
        box = Box.objects.create(makerspace=space, label="Evidence")
        scan = model.objects.create(makerspace=space, actor=actor, box=box, context="issue")
    else:
        scan = model.objects.create(makerspace=space, actor=actor, qr_code=qr, context="issue")
    before = rows()
    if mutation in {"save", "delete"}:
        with pytest.raises(RuntimeError, match=f"{model.__name__} rows are immutable[.]"):
            getattr(scan, mutation)()
    else:
        assert connection.vendor == "postgresql", "The immutable-history proof requires the production database"
        with pytest.raises(DatabaseError, match="append-only/immutable table: (UPDATE|DELETE) not allowed"):
            with transaction.atomic():
                queryset = model.objects.filter(pk=scan.pk)
                queryset.update(context="return") if mutation == "update" else queryset.delete()
    assert rows() == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", SCANS)
@pytest.mark.parametrize("target_type", [value for value in QrCode.TargetType.values if value != "member_card"])
def test_deleted_scanner_targets_are_concealed_before_scan_and_audit_writes(native, operation, target_type):
    space, _, client, _, _, _ = world(native)
    qr = QrCode.objects.create(makerspace=space, target_type=target_type, target_id=99999999)
    client.raise_request_exception = False
    before = rows()
    response = send(client, operation[1], reverse(operation[0]), {
        "makerspace_id": space.pk, "payload": qr.payload, "context": "issue"})
    assert response_pair(response) == (404, "not_found")
    assert rows() == before
