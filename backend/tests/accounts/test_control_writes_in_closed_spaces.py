"""Every /control/ page that writes into a space answers for a paused, archived, moving and moved one.

The pages come from the declared list of hand-written routes, so a new page is red until it says how it writes.
"""

import uuid
from datetime import timedelta

import pytest
from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.makerspaces import security_settings_registry as registry
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.models import SourceMigrationGate
from tests.accounts.test_control_routed_pages import PAGES, _routes, _usual
from tests.r2_superadmin_local.helpers import space
from tests.r2_superadmin_local.rcp_control import super_client

pytestmark = pytest.mark.django_db

PAGE = "admin:makerspaces_makerspace_"


def _own(name, body):
    return lambda lab, client: (reverse(PAGE + name, args=[lab.pk]), body(lab))


def _review(lab, client):
    from tests.accounts.test_control_pages_paused_space import _request_and_count

    return _request_and_count(lab)["reject"][:2]


def _count(lab, client):
    from tests.accounts.test_control_pages_paused_space import _request_and_count

    return _request_and_count(lab)["count"][:2]


def _product(lab):
    return InventoryProduct.objects.create(makerspace=lab, name="Moved part", total_quantity=5, available_quantity=5)


def _transfer(lab, client):
    other = space("transfer-target")
    return reverse("admin:operations_stocktransfer_add"), {
        "source_makerspace": lab.pk, "destination_makerspace": other.pk, "product": _product(lab).pk,
        "quantity": 1, "reason": "Shared with the other space"}


def _bulk_import(lab, client):
    """The preview is made while the space is open; the closed space then meets the apply."""
    url = reverse("admin:inventory_inventoryproduct_bulk_import")
    upload = SimpleUploadedFile("stock.csv", b"name,total_quantity,available_quantity\nImported part,1,1\n", content_type="text/csv")
    assert client.post(url, {"makerspace": lab.pk, "file": upload}).status_code == 200
    return url, {"apply": "1", "makerspace": lab.pk}


def _invite(lab):
    role = lab.roles.exclude(slug="member").values_list("slug", flat=True).first()
    return {"email": "new@example.com", "roles": [role]}


WRITES = {
    "admin:makerspaces_makerspace_capability_purge": [
        _own("capability_purge", lambda lab: {"key": "events", "confirm": "events"})],
    "admin:makerspaces_makerspace_security": [_own("security", lambda lab: {
        "action": "lock", "key": next(s.key for s in registry.REGISTRY if s.kind == registry.BOOL)})],
    "admin:makerspaces_makerspace_keys": [
        _own("keys", lambda lab: {"action": "rotate_publishable_key"}),
        _own("keys", lambda lab: {"action": "rotate_dek"})],
    "admin:makerspaces_makerspace_create_staff_account": [_own("create_staff_account", _invite)],
    "admin:makerspaces_makerspace_backup": [_own("backup", lambda lab: {"action": "backup_now"})],
    "admin:hardware_requests_hardwarerequest_review": [_review],
    "admin:operations_stocktakesession_count": [_count],
    "admin:operations_stocktransfer_add": [_transfer],
    "admin:inventory_inventoryproduct_bulk_import": [_bulk_import],
}
NOT_A_SPACE_WRITE = {
    "admin:accounts_nativeappregistration_mobile_readiness": "read only",
    "admin:accounts_user_pii_reveal": "a window to read one person, not a write into a space",
    "admin:auth_user_password_change": "the account, not a space",
    "admin:password_change": "the account, not a space",
    "admin:backup_backuparchive_notice": "redirect only",
    "admin:backup_backupkeyfingerprint_keys": "the platform's backup keys",
    "admin:backup_platformbackupsettings_console": "the whole server",
    "admin:hosting_requests_hostingrequest_create_makerspace": "redirect only",
    "admin:managed_hosting_spacehostingtype_limits": "read only",
    "admin:makerspaces_makerspace_space_restore": "the restore service refuses a freeze, tests/backup/"
                                                  "test_space_restore_gate_refusal.py",
    "admin:tenant_migration_selfhostmoverequest_run": "the move itself works on a space that is closed",
    "control-rls": "read only",
    "control-storage": "read only",
}


def test_every_page_says_whether_it_writes_into_a_space():
    assert set(WRITES) | set(NOT_A_SPACE_WRITE) == set(PAGES)
    assert set(_routes()) - _usual() <= set(PAGES)


def _close(lab, state):
    if state == "paused":
        Makerspace.objects.filter(pk=lab.pk).update(lifecycle_state="suspended")
    elif state == "archived":
        Makerspace.objects.filter(pk=lab.pk).update(archived_at=timezone.now())
    else:
        SourceMigrationGate.objects.create(
            makerspace=lab, state="quiesced" if state == "moving" else "migrated_out", owner_id=uuid.uuid4(),
            heartbeat_at=timezone.now(), lease_expires_at=timezone.now() + timedelta(hours=1))


def _written(lab):
    return set(AuditLog.objects.filter(makerspace=lab).exclude(
        action="space_control.superadmin_bypass").values_list("pk", flat=True))


@pytest.mark.parametrize("state", ["paused", "archived", "moving", "moved"])
@pytest.mark.parametrize("page,write", [(page, write) for page, writes in WRITES.items() for write in writes])
def test_a_closed_space_gets_an_answer_and_a_space_that_left_is_not_written(monkeypatch, page, write, state):
    monkeypatch.setattr("apps.backup.views_archives._dispatch", lambda archive: None)
    lab = space("writes-lab")
    features = [key for key in lab.enabled_features if not key.startswith("events")]
    lab.enabled_features = sorted({*features, "staff.invitations"})
    lab.enabled_modules = sorted({*lab.enabled_modules, "inventory", "hardware_requests", "stocktake",
                                  "stock_transfers", "bulk_import"})
    lab.save(update_fields=["enabled_features", "enabled_modules"])
    _root, client = super_client()
    url, body = write(lab, client)
    _close(lab, state)
    before = _written(lab)

    response = client.post(url, body)

    said = [str(m) for m in get_messages(response.wsgi_request)] if response.status_code != 423 else []
    page_text = response.content.decode(errors="replace")
    errors = page_text[page_text.find("errorlist"):][:200] if "errorlist" in page_text else ""
    answer = " ".join(said) + errors
    assert "ErrorDetail" not in answer and "tenant_gated" not in answer and "Not found." not in answer
    # Staff roles are not managed at all in an archived space (the permission rule answers).
    refused_by_role = state == "archived" and page.endswith("create_staff_account")
    allowed = {403} if refused_by_role else {200, 302, 423} if state in {"moving", "moved"} else {200, 302}
    assert response.status_code in allowed
    assert refused_by_role or response.status_code == 423 or answer
    if state in {"moving", "moved"}:
        assert _written(lab) == before
    elif state == "paused" and not page.endswith("capability_purge") and body.get("action") != "rotate_dek":
        assert _written(lab) != before, answer  # paused is open to the superadmin's repair
