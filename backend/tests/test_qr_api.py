from tests.p3_fixbe_helpers import staff_presence
import pytest
from django.db import connection
from django.test import override_settings
from rest_framework.test import APIClient

from apps.boxes.models import QrCode, QrScanEvent
from apps.evidence.models import EvidencePhoto
from apps.accounts.models import User
from apps.inventory.models import InventoryProduct
from apps.makerspaces.models import MakerspaceMembership
from apps.presence import services as presence
from tests.return_helpers import (
    authenticated_client,
    make_accepted_request,
    make_member,
    make_product,
    make_space,
    make_user,
)
from tests.handout_roles import make_handout_member

pytestmark = pytest.mark.django_db


def test_qr_scan_rejects_cross_makerspace_request():
    space_a = make_space("qr-scan-a")
    space_b = make_space("qr-scan-b")
    admin = make_member("qr-scan-admin", space_a)
    product_a = make_product(space_a)
    qr = QrCode.objects.create(
        makerspace=space_a,
        target_type=QrCode.TargetType.PRODUCT,
        target_id=product_a.id,
    )
    foreign_request = make_accepted_request(space_b, make_product(space_b), 1)

    response = authenticated_client(admin).post(
        "/api/v1/admin/qr/scan",
        {
            "payload": qr.payload,
            "context": QrScanEvent.Context.ISSUE,
            "request_id": foreign_request.id,
        },
        format="json",
    )

    assert response.status_code == 400
    assert QrScanEvent.objects.count() == 0


@override_settings(API_CLIENT_AUTH_REQUIRED=False)
def test_cannot_revoke_qr_with_outstanding_loan():
    makerspace = make_space("qr-revoke-loan")
    admin = make_member("qr-revoke-admin", makerspace)
    product = make_product(makerspace, public_self_checkout_enabled=True)
    qr = QrCode.objects.create(
        makerspace=makerspace,
        target_type=QrCode.TargetType.PRODUCT,
        target_id=product.id,
    )

    borrower = make_member("qr-revoke-borrower", makerspace, membership_role="custom", role="requester")
    staff_presence(borrower, makerspace, 60)
    checkout = authenticated_client(borrower).post(
        f"/api/v1/public/{makerspace.slug}/tools/checkout",
        {
            "payload": qr.payload,
            "evidence_id": _public_issue_evidence(makerspace, borrower, "member-1").id,
        },
        format="json",
    )
    assert checkout.status_code == 201

    response = authenticated_client(admin).post(f"/api/v1/admin/qr/{qr.id}/revoke")

    assert response.status_code == 400
    qr.refresh_from_db()
    assert qr.status == QrCode.Status.ACTIVE


@pytest.mark.django_db(transaction=True)
def test_admin_can_create_scan_and_revoke_box_qr():
    assert not connection.in_atomic_block
    makerspace = make_space("qr-api")
    admin = make_member("qr-admin", makerspace)
    client = authenticated_client(admin)

    created = client.post(
        "/api/v1/admin/qr/boxes",
        {"makerspace_id": makerspace.id, "label": "Return Bin"},
        format="json",
    )
    qr = QrCode.objects.get(target_type=QrCode.TargetType.BOX)
    scanned = client.post(
        "/api/v1/admin/qr/scan",
        {"payload": qr.payload, "context": QrScanEvent.Context.INVENTORY_CHECK},
        format="json",
    )
    from apps.encryption.write_fence import TENANT_LOCK_NAMESPACE

    order = []

    def observe_locks(execute, sql, params, many, context):
        if 'FROM "boxes_qrcode"' in sql and "FOR UPDATE" not in sql:
            order.append("QR discovery")
        if "pg_advisory_xact_lock_shared" in sql and tuple(params) == (TENANT_LOCK_NAMESPACE, makerspace.pk):
            order.append("tenant fence")
        if 'FROM "makerspaces_makerspace"' in sql and "FOR NO KEY UPDATE" in sql:
            order.append("makerspace lock")
        if 'FROM "boxes_qrcode"' in sql and "FOR UPDATE" in sql:
            order.append("QR lock")
        return execute(sql, params, many, context)

    with connection.execute_wrapper(observe_locks):
        revoked = client.post(f"/api/v1/admin/qr/{qr.id}/revoke")

    assert created.status_code == 201
    assert scanned.status_code == 201
    assert scanned.data["target"]["type"] == "box"
    assert (revoked.status_code, revoked.data.get("code")) == (200, None)
    assert revoked.data["status"] == QrCode.Status.REVOKED
    assert order.index("QR discovery") < order.index("tenant fence") < order.index("makerspace lock") < order.index("QR lock")
    assert order.count("QR lock") == 1
    qr.refresh_from_db()
    assert qr.status == QrCode.Status.REVOKED
    from apps.audit.models import AuditLog
    assert AuditLog.objects.filter(action="qr.revoked", actor=admin, makerspace=makerspace, target_id=str(qr.pk)).count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.allow_unadmitted_write(reason="The test itself moves the label inside the request.")
def test_revoke_rechecks_the_qr_makerspace_after_locking(monkeypatch):
    from apps.core import lock_order

    source, destination = make_space("qr-revoke-source"), make_space("qr-revoke-destination")
    actor = make_member("qr-revoke-source-admin", source)
    qr = QrCode.objects.create(makerspace=source, target_type=QrCode.TargetType.PRODUCT,
                               target_id=make_product(source).pk)
    target = make_product(destination)
    lock_space = lock_order.lock_makerspace_rows
    moves = []

    def simulate_rebind_before_lock(ids, **kwargs):
        assert set(ids) == {source.pk}
        moves.append(QrCode.objects.filter(pk=qr.pk).update(makerspace=destination, target_id=target.pk))
        return lock_space(ids, **kwargs)

    monkeypatch.setattr(lock_order, "lock_makerspace_rows", simulate_rebind_before_lock)
    response = authenticated_client(actor).post(f"/api/v1/admin/qr/{qr.pk}/revoke")

    assert moves == [1]
    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    qr.refresh_from_db()
    assert qr.status == QrCode.Status.ACTIVE and qr.revoked_at is None


@pytest.mark.django_db(transaction=True)
@pytest.mark.allow_unadmitted_write(reason="The test itself makes the space read-only inside the request.")
def test_revoke_rechecks_read_only_after_makerspace_lock(monkeypatch):
    from django.utils import timezone

    from apps.audit.models import AuditLog
    from apps.core import lock_order
    from apps.space_controls.models import SpaceControlState

    space = make_space("qr-revoke-read-only-race")
    actor = make_member("qr-revoke-read-only-manager", space)
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT,
                               target_id=make_product(space).pk)
    lock = lock_order.lock_makerspace_rows
    changes = []

    def switch_before_lock(ids, **kwargs):
        changes.append(set(ids))
        SpaceControlState.objects.update_or_create(makerspace=space, defaults={
            "read_only_at": timezone.now(), "read_only_source": SpaceControlState.ReadOnlySource.MANUAL,
        })
        return lock(ids, **kwargs)

    monkeypatch.setattr(lock_order, "lock_makerspace_rows", switch_before_lock)
    response = authenticated_client(actor).post(f"/api/v1/admin/qr/{qr.pk}/revoke")

    assert changes == [{space.pk}]
    assert (response.status_code, response.json()["code"]) == (423, "space_read_only")
    qr.refresh_from_db()
    assert (qr.status, qr.revoked_at) == (QrCode.Status.ACTIVE, None)
    assert not AuditLog.objects.filter(action="qr.revoked", target_id=str(qr.pk)).exists()


@pytest.mark.django_db(transaction=True)
@override_settings(API_CLIENT_AUTH_REQUIRED=False)
def test_qr_revocation_rolls_back_when_its_audit_cannot_be_written(monkeypatch):
    from apps.audit import services as audit
    from apps.audit.models import AuditLog

    assert not connection.in_atomic_block
    makerspace = make_space("qr-revoke-rollback")
    admin = make_member("qr-revoke-rollback-admin", makerspace)
    product = make_product(makerspace)
    qr = QrCode.objects.create(makerspace=makerspace, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    original = audit.record
    reached = []

    def refuse_revocation_audit(actor, action, *args, **kwargs):
        if action == "qr.revoked":
            reached.append(action)
            raise RuntimeError("Synthetic QR audit failure")
        return original(actor, action, *args, **kwargs)

    monkeypatch.setattr(audit, "record", refuse_revocation_audit)
    with pytest.raises(RuntimeError, match="Synthetic QR audit failure"):
        authenticated_client(admin).post(f"/api/v1/admin/qr/{qr.pk}/revoke")
    assert reached == ["qr.revoked"]
    qr.refresh_from_db()
    assert qr.status == QrCode.Status.ACTIVE and qr.revoked_at is None
    assert not AuditLog.objects.filter(action="qr.revoked", target_id=str(qr.pk)).exists()


@pytest.mark.django_db(transaction=True)
def test_direct_qr_revocation_rolls_back_when_its_audit_cannot_be_written(monkeypatch):
    from apps.audit import services as audit
    from apps.audit.models import AuditLog
    from apps.boxes.services import revoke_qr_code

    assert not connection.in_atomic_block
    space = make_space("qr-direct-rollback")
    actor = make_member("qr-direct-rollback-admin", space)
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    original, reached = audit.record, []

    def refuse_revocation_audit(actor, action, *args, **kwargs):
        if action == "qr.revoked":
            reached.append(action)
            raise RuntimeError("Synthetic direct QR audit failure")
        return original(actor, action, *args, **kwargs)

    monkeypatch.setattr(audit, "record", refuse_revocation_audit)
    with pytest.raises(RuntimeError, match="Synthetic direct QR audit failure"):
        revoke_qr_code(actor, qr)
    assert reached == ["qr.revoked"]
    qr.refresh_from_db()
    assert qr.status == QrCode.Status.ACTIVE and qr.revoked_at is None
    assert not AuditLog.objects.filter(action="qr.revoked", target_id=str(qr.pk)).exists()


@pytest.mark.django_db(transaction=True)
def test_direct_qr_revocation_rechecks_a_stale_active_object():
    from apps.audit.models import AuditLog
    from apps.boxes.services import revoke_qr_code
    from rest_framework.exceptions import ValidationError

    assert not connection.in_atomic_block
    space = make_space("qr-stale-active")
    actor = make_member("qr-stale-active-admin", space)
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    stale = QrCode.objects.get(pk=qr.pk)
    revoked = revoke_qr_code(actor, qr)
    assert revoked.status == QrCode.Status.REVOKED
    with pytest.raises(ValidationError, match="already revoked"):
        revoke_qr_code(actor, stale)
    assert AuditLog.objects.filter(action="qr.revoked", target_id=str(qr.pk)).count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("moved", [False, True])
def test_direct_qr_revocation_refuses_a_missing_or_moved_row(moved):
    from apps.audit.models import AuditLog
    from apps.boxes.services import revoke_qr_code
    from rest_framework.exceptions import ValidationError

    assert not connection.in_atomic_block
    space = make_space("qr-stale-scope")
    actor = make_member("qr-stale-scope-admin", space)
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    stale = QrCode.objects.get(pk=qr.pk)
    if moved:
        other = make_space("qr-new-scope")
        other_product = make_product(other)
        # Simulate a committed cross-space rebind after the caller's original lookup.
        QrCode.objects.filter(pk=qr.pk).update(makerspace=other, target_id=other_product.pk)
    else:
        qr.delete()
    with pytest.raises(ValidationError, match="no longer available"):
        revoke_qr_code(actor, stale)
    assert not AuditLog.objects.filter(action="qr.revoked", target_id=str(stale.pk)).exists()
    if moved:
        current = QrCode.objects.get(pk=stale.pk)
        assert current.makerspace_id == other.pk and current.status == QrCode.Status.ACTIVE


def test_guest_admin_cannot_manage_qr():
    makerspace = make_space("qr-deny")
    guest = make_handout_member("qr-guest", makerspace)

    response = authenticated_client(guest).post(
        "/api/v1/admin/qr/boxes",
        {"makerspace_id": makerspace.id, "label": "Denied"},
        format="json",
    )

    assert (response.status_code, response.data.get("code")) == (403, "permission_denied")


@pytest.mark.parametrize(
    ("membership_role", "global_role"),
    [
        (MakerspaceMembership.Role.INVENTORY_MANAGER, User.Role.REQUESTER),
        (MakerspaceMembership.Role.SPACE_MANAGER, User.Role.SPACE_MANAGER),
    ],
)
def test_suspended_qr_manager_cannot_manage_qr(membership_role, global_role):
    makerspace = make_space(f"qr-suspended-{membership_role}")
    user = make_member(
        f"qr-suspended-{membership_role}",
        makerspace,
        membership_role=membership_role,
        role=global_role,
    )
    user.access_status = User.AccessStatus.SUSPENDED
    user.save(update_fields=["access_status"])

    response = authenticated_client(user).post(
        "/api/v1/admin/qr/boxes",
        {"makerspace_id": makerspace.id, "label": "Denied"},
        format="json",
    )

    assert response.status_code == 403


def test_must_change_password_superadmin_cannot_manage_qr():
    makerspace = make_space("qr-password-rotate")
    superadmin = make_user(
        "qr-password-rotate-super",
        role=User.Role.SUPERADMIN,
        access_status=User.AccessStatus.ACTIVE,
        must_change_password=True,
    )

    response = authenticated_client(superadmin).post(
        "/api/v1/admin/qr/boxes",
        {"makerspace_id": makerspace.id, "label": "Denied"},
        format="json",
    )

    assert response.status_code == 403
    assert QrCode.objects.count() == 0


def test_suspended_staff_cannot_resolve_qr():
    makerspace = make_space("qr-resolve-suspended")
    staff = make_member("qr-resolve-suspended-manager", makerspace)
    staff.access_status = User.AccessStatus.SUSPENDED
    staff.save(update_fields=["access_status"])
    product = make_product(makerspace)
    qr = QrCode.objects.create(
        makerspace=makerspace,
        target_type=QrCode.TargetType.PRODUCT,
        target_id=product.id,
    )

    response = authenticated_client(staff).post(
        "/api/v1/admin/qr/resolve",
        {"payload": qr.payload},
        format="json",
    )

    assert response.status_code == 403
    assert QrScanEvent.objects.count() == 0


def test_qr_scan_event_is_immutable_at_model_and_db():
    makerspace = make_space("qr-immutable")
    admin = make_member("qr-immutable-admin", makerspace)
    product = make_product(makerspace)
    qr = QrCode.objects.create(
        makerspace=makerspace,
        target_type=QrCode.TargetType.PRODUCT,
        target_id=product.id,
        created_by=admin,
    )
    scan = QrScanEvent.objects.create(
        makerspace=makerspace,
        qr_code=qr,
        actor=admin,
        context=QrScanEvent.Context.INVENTORY_CHECK,
    )

    with pytest.raises(RuntimeError):
        scan.save()
    if connection.vendor == "postgresql":
        with pytest.raises(Exception):
            QrScanEvent.objects.filter(pk=scan.pk).update(context=QrScanEvent.Context.REASSIGNMENT)

def test_qr_actions_hide_foreign_and_non_manageable_qr_ids():
    own_space = make_space("qr-hide-own")
    foreign_space = make_space("qr-hide-foreign")
    own_admin = make_member("qr-hide-own-admin", own_space)
    guest = make_handout_member("qr-hide-guest", own_space)
    own_qr = QrCode.objects.create(
        makerspace=own_space,
        target_type=QrCode.TargetType.PRODUCT,
        target_id=make_product(own_space).id,
    )
    foreign_qr = QrCode.objects.create(
        makerspace=foreign_space,
        target_type=QrCode.TargetType.PRODUCT,
        target_id=make_product(foreign_space).id,
    )

    client = authenticated_client(own_admin)
    missing_id = QrCode.objects.latest("pk").pk + 1
    for request, action in ((client.get, "print"), (client.post, "revoke")):
        foreign = request(f"/api/v1/admin/qr/{foreign_qr.id}/{action}")
        missing = request(f"/api/v1/admin/qr/{missing_id}/{action}")
        assert (foreign.status_code, foreign.data["code"]) == (404, "not_found")
        assert (missing.status_code, missing.content) == (foreign.status_code, foreign.content)

    # Decisions 593(1), 733 and 744 give local staff without MANAGE_QR a 403.
    guest_client = authenticated_client(guest)
    for request, action in ((guest_client.get, "print"), (guest_client.post, "revoke")):
        response = request(f"/api/v1/admin/qr/{own_qr.id}/{action}")
        assert (response.status_code, response.data["code"]) == (403, "permission_denied")
    own_qr.refresh_from_db()
    assert own_qr.status == QrCode.Status.ACTIVE


def test_qr_resolve_and_scan_hide_foreign_payloads():
    own_space = make_space("qr-payload-own")
    foreign_space = make_space("qr-payload-foreign")
    own_admin = make_member("qr-payload-own-admin", own_space)
    foreign_qr = QrCode.objects.create(
        makerspace=foreign_space,
        target_type=QrCode.TargetType.PRODUCT,
        target_id=make_product(foreign_space).id,
    )
    client = authenticated_client(own_admin)

    resolved = client.post("/api/v1/admin/qr/resolve", {"payload": foreign_qr.payload}, format="json")
    scanned = client.post(
        "/api/v1/admin/qr/scan",
        {"payload": foreign_qr.payload, "context": QrScanEvent.Context.INVENTORY_CHECK},
        format="json",
    )

    assert resolved.status_code == 404
    assert scanned.status_code == 404
    assert QrScanEvent.objects.count() == 0


def test_qr_scan_endpoint_rejects_internal_only_context():
    makerspace = make_space("qr-scan-context")
    admin = make_member("qr-scan-context-admin", makerspace)
    qr = QrCode.objects.create(
        makerspace=makerspace,
        target_type=QrCode.TargetType.PRODUCT,
        target_id=make_product(makerspace).id,
    )

    response = authenticated_client(admin).post(
        "/api/v1/admin/qr/scan",
        {"payload": qr.payload, "context": QrScanEvent.Context.REASSIGNMENT},
        format="json",
    )

    assert response.status_code == 400
    assert QrScanEvent.objects.count() == 0

def test_qr_rebind_hides_foreign_source_qr_id():
    own_space = make_space("qr-rebind-hide-own")
    foreign_space = make_space("qr-rebind-hide-foreign")
    own_admin = make_member("qr-rebind-hide-admin", own_space)
    target = make_product(own_space)
    foreign_qr = QrCode.objects.create(
        makerspace=foreign_space,
        target_type=QrCode.TargetType.PRODUCT,
        target_id=make_product(foreign_space).id,
    )

    response = authenticated_client(own_admin).post(
        f"/api/v1/admin/qr/{foreign_qr.id}/rebind-target",
        {"target_type": QrCode.TargetType.PRODUCT, "target_id": target.id},
        format="json",
    )

    assert response.status_code == 404


def _public_issue_evidence(makerspace, uploaded_by, identifier):
    return EvidencePhoto.objects.create(
        makerspace=makerspace,
        evidence_type=EvidencePhoto.EvidenceType.ISSUE,
        object_key=f"evidence/{makerspace.id}/issue/{identifier}-{EvidencePhoto.objects.count() + 1}",
        uploaded_by=uploaded_by,
    )

