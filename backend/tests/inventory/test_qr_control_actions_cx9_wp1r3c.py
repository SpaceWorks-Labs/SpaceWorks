"""Registered QR control actions and immutable-history admin permissions."""
import pytest
from django.contrib import admin, messages
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory

from apps.boxes.models import BoxScan, QrCode, QrScanEvent
from apps.makerspaces.capabilities import FEATURES
from apps.makerspaces.module_registry import BY_KEY
from tests.inventory.qr_census_support_cx9_wp1r3c import actions, audit_cursor, rows, world
from tests.r2_superadmin_local.helpers import superadmin

pytestmark = [pytest.mark.django_db, pytest.mark.area_qr_management, pytest.mark.area_scanner]


def test_core_scanner_and_qr_have_no_optional_module_or_child_capability_to_toggle():
    assert all(BY_KEY[key].is_core for key in ("scanner", "qr_management"))
    assert {key for key, feature in FEATURES.items() if feature.parent_module in {"scanner", "qr_management"}} == set()


def test_every_registered_qr_control_action_and_read_only_history_admin_is_accounted_for():
    assert set(admin.site._registry[QrCode].actions) == {"revoke_selected", "rebind_selected"}
    operator = superadmin("r3c-history-control")
    request = RequestFactory().get("/control/")
    request.user = operator
    for model in (BoxScan, QrScanEvent):
        model_admin = admin.site._registry[model]
        assert model_admin.has_add_permission(request) is False
        assert model_admin.has_change_permission(request) is False
        assert model_admin.has_delete_permission(request) is False


@pytest.mark.parametrize("name", ["revoke_selected", "rebind_selected"])
@pytest.mark.parametrize("status", QrCode.Status.values)
def test_every_registered_qr_action_uses_the_workflow_and_audits_only_a_real_change(name, status):
    space, _, _, _, target, qr = world(False)
    operator = superadmin("r3c-qr-control")
    qr.status = status
    qr.save(update_fields=["status"])
    data = {"apply": "1", "target_type": "product", "product_target": str(target.pk), "new_name": "Renamed"}
    request = RequestFactory().post("/control/", data)
    request.user, request.session = operator, {}
    request._messages = FallbackStorage(request)
    before, cursor = rows(), audit_cursor()
    result = getattr(admin.site._registry[QrCode], name)(request, QrCode.objects.filter(pk=qr.pk))
    assert result is None
    notices = [(notice.level, str(notice)) for notice in get_messages(request)]
    if status == "revoked":
        assert rows() == before
        assert notices == ([(messages.WARNING, f"{qr.pk}: QR code is already revoked."),
                            (messages.WARNING, "Revoked 0 QR code(s); skipped 1.")]
                           if name == "revoke_selected" else [(messages.ERROR, "QR code is not active.")])
    elif name == "revoke_selected":
        qr.refresh_from_db()
        assert (qr.status, qr.revoked_at is not None) == ("revoked", True)
        assert actions(cursor) == ["qr.revoked"]
        assert notices == [(messages.SUCCESS, "Revoked 1 QR code(s); skipped 0.")]
    else:
        qr.refresh_from_db()
        target.refresh_from_db()
        assert (qr.target_id, target.name) == (target.pk, "Renamed")
        assert actions(cursor) == ["inventory.renamed", "qr.rebound"]
        assert list(QrScanEvent.objects.filter(qr_code=qr).values_list("context", "actor_id")) == [("reassignment", operator.pk)]
        assert notices == [(messages.SUCCESS, f"Rebound QR {qr.payload}.")]
