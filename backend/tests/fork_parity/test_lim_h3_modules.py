import pytest
from datetime import timedelta
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from apps.makerspaces.module_install import install_module, uninstall_module
from apps.makerspaces.models_membership_freeze import MembershipFreeze
from apps.operations.models import QrPrintBatch, QrPrintBatchItem
from tests.accounts.reauth_helpers import session_token
from tests.makerspaces.test_membership_plans import member
from tests.modules.switch_matrix_helpers import live_space
from tests.return_helpers import authenticated_client, make_member, make_product, make_space, make_user


pytestmark = pytest.mark.django_db(transaction=True)


def _batch(space):
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)
    batch = QrPrintBatch.objects.create(makerspace=space, title="Labels")
    QrPrintBatchItem.objects.create(batch=batch, qr_code=qr, label_text="Label",
                                   target_type=qr.target_type, target_id=qr.target_id)
    return batch, qr


def test_module_purge_counts_cascades_and_only_deletes_after_superadmin_confirmation(settings):
    space = make_space("h3-purge")
    away = make_space("h3-purge-away")
    batch, qr = _batch(space)
    _batch(away)
    root = make_user("h3-purge-root", role=User.Role.SUPERADMIN)
    client = authenticated_client(root)
    url = reverse("admin-module-purge", args=[space.pk])
    body = {"key": "qr_print_batches", "confirm": "qr_print_batches"}
    install_module(space, body["key"])
    result = client.get(url, {"key": body["key"]})
    assert (result.status_code, result.data["code"]) == (409, "purge_refused")
    uninstall_module(space, body["key"])

    before = AuditLog.objects.filter(action="makerspace.module_purge_started").count()
    result = client.get(url, {"key": body["key"]})
    assert (result.status_code, result.data.get("code")) == (200, None)
    assert result.data["preview"]["counts"] == {"operations.QrPrintBatch": 1, "operations.QrPrintBatchItem": 1}
    assert batch.items.count() == 1
    assert AuditLog.objects.filter(action="makerspace.module_purge_started").count() == before
    manager = authenticated_client(make_member("h3-purge-manager", space))
    refused = manager.get(url, {"key": body["key"]})
    assert (refused.status_code, refused.data["code"]) == (403, "permission_denied")
    stale = APIClient()
    if settings.PLATFORM_STAFF_ORIGINS:
        stale.credentials(HTTP_ORIGIN=settings.PLATFORM_STAFF_ORIGINS[0])
    stale.force_authenticate(user=root, token=session_token(root))
    refused = stale.post(url, body, format="json")
    assert (refused.status_code, refused.data["code"]) == (403, "recent_reauth_required")
    refused = client.post(url, {**body, "confirm": "wrong"}, format="json")
    assert (refused.status_code, refused.data["code"]) == (400, "confirm_mismatch")
    assert batch.items.count() == 1

    result = client.post(url, body, format="json")
    assert (result.status_code, result.data.get("code")) == (200, None)
    assert not QrPrintBatch.objects.filter(pk=batch.pk).exists()
    assert QrPrintBatchItem.objects.filter(batch__makerspace=away).count() == 1
    assert QrCode.objects.filter(pk=qr.pk).exists()
    completed = AuditLog.objects.get(action="makerspace.module_purged", actor=root)
    assert completed.meta["makerspace_id"] == space.pk
    assert completed.meta["module"] == body["key"]


def test_uninstall_precheck_shares_core_dependency_and_tenant_rules():
    space = make_space("h3-uninstall")
    away = make_space("h3-uninstall-away")
    install_module(space, "membership")
    actor = make_member("h3-switch-manager", space)
    client = authenticated_client(actor)
    url = reverse("admin-module-uninstall", args=[space.pk])
    before = list(space.enabled_modules), list(space.enabled_features), AuditLog.objects.count()
    for key in ("scanner", "member_accounts"):
        response = client.get(url, {"key": key})
        assert (response.status_code, response.data["code"]) == (400, "module_uninstall_refused")
    response = client.get(url, {"key": "membership"})
    assert (response.status_code, response.data.get("code"), response.data["installed"]) == (200, None, True)
    response = client.get(reverse("admin-module-uninstall", args=[away.pk]), {"key": "membership"})
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    space.refresh_from_db()
    assert (space.enabled_modules, space.enabled_features, AuditLog.objects.count()) == before


def test_uninstall_precheck_reports_the_same_active_pause_refusal_as_the_write():
    space = live_space("h3-pause-precheck", {"member_accounts", "membership"}, {"membership.freeze"})
    membership = member("h3-paused-person", space)
    now = timezone.now()
    pause = MembershipFreeze.objects.create(makerspace=space, membership=membership,
                                            starts_at=now, resume_at=now + timedelta(days=7))
    client = authenticated_client(make_member("h3-pause-manager", space))
    url = reverse("admin-module-uninstall", args=[space.pk])
    before = AuditLog.objects.count()
    body = {"key": "membership"}
    for response in (client.get(url, body), client.post(url, body, format="json")):
        assert (response.status_code, response.data["code"], response.data["count"]) == (409, "pauses_active", 1)
    pause.refresh_from_db()
    space.refresh_from_db()
    assert pause.status == MembershipFreeze.Status.ACTIVE
    assert "membership" in space.enabled_modules
    assert AuditLog.objects.count() == before
