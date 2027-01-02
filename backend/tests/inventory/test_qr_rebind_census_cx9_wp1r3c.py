"""Real source/target enums and both active-loan QR addressing shapes."""
import pytest
from django.urls import reverse

from apps.boxes.models import Box, QrCode, QrScanEvent
from apps.boxes.serializers import QrRebindTargetSerializer
from apps.hardware_requests.models import PublicToolLoan
from apps.inventory.models import InventoryAsset
from tests.inventory.qr_census_support_cx9_wp1r3c import actions, audit_cursor, rows, world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send
from tests.return_helpers import make_issued_request

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_management, pytest.mark.area_scanner]
TARGETS = tuple(QrRebindTargetSerializer().fields["target_type"].choices)
SOURCES = tuple(value for value in QrCode.TargetType.values if value != "member_card")


def test_all_rebind_source_and_target_enum_members_have_cases():
    assert set(SOURCES) == {"product", "asset", "box"}
    assert set(TARGETS) == {"product", "asset"}


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("source_type", SOURCES)
@pytest.mark.parametrize("target_type", TARGETS)
def test_every_same_tenant_rebind_shape_has_exact_target_rename_scan_and_audit(native, source_type, target_type):
    space, actor, client, product, target, original = world(native)
    if source_type == "product":
        qr = original
    else:
        source = (Box.objects.create(makerspace=space, label="Source") if source_type == "box" else
                  InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Source"))
        qr = QrCode.objects.create(makerspace=space, target_type=source_type, target_id=source.pk)
    destination = (target if target_type == "product" else
                   InventoryAsset.objects.create(makerspace=space, product=target, asset_tag="Destination"))
    cursor = audit_cursor()
    response = send(client, "POST", reverse("qr-rebind-target", args=[qr.pk]), {
        "target_type": target_type, "target_id": destination.pk, "new_name": "Renamed Ω"})
    assert response_pair(response) == (200, None)
    qr.refresh_from_db()
    destination.refresh_from_db()
    assert (qr.makerspace_id, qr.target_type, qr.target_id) == (space.pk, target_type, destination.pk)
    assert getattr(destination, "name" if target_type == "product" else "asset_tag") == "Renamed Ω"
    assert actions(cursor) == ["inventory.renamed", "qr.rebound"]
    assert list(QrScanEvent.objects.filter(qr_code=qr).values_list("makerspace_id", "actor_id", "context")) == [
        (space.pk, actor.pk, "reassignment")]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("primary", [False, True])
@pytest.mark.parametrize("name", ["qr-rebind-target", "qr-revoke"])
def test_every_identity_mutator_refuses_primary_or_secondary_outstanding_loan_without_changes(native, primary, name):
    space, actor, client, product, target, qr = world(native)
    request = make_issued_request(space, actor, [(product, 1)])
    PublicToolLoan.objects.create(makerspace=space, request=request, requester=request.requester,
        qr_code=qr if primary else None, qr_ids=[qr.pk], target_type="product", target_id=product.pk,
        target_label=product.name)
    before = rows()
    with no_domain_writes():
        response = send(client, "POST", reverse(name, args=[qr.pk]), {
            "target_type": "product", "target_id": target.pk})
    if name == "qr-rebind-target":
        assert response_pair(response) == (409, "conflict")
        assert response.data == {"detail": "Cannot rebind a QR with an outstanding loan.", "code": "conflict"}
    else:
        assert response_pair(response) == (400, None)
        assert response.data == ["Cannot revoke a QR code with an outstanding loan."]
    assert rows() == before


@pytest.mark.parametrize("native", [False, True])
def test_target_identity_conflict_is_exact_and_never_moves_or_renames_the_qr(native):
    space, _, client, _, target, qr = world(native)
    QrCode.objects.create(makerspace=space, target_type="product", target_id=target.pk)
    before = rows()
    with no_domain_writes():
        response = send(client, "POST", reverse("qr-rebind-target", args=[qr.pk]), {
            "target_type": "product", "target_id": target.pk, "new_name": "Must not persist"})
    assert response_pair(response) == (409, "conflict")
    assert response.data == {"detail": "Target already has an active QR code.", "code": "conflict"}
    assert rows() == before
