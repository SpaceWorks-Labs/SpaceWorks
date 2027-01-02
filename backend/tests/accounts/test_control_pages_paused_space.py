"""A paused space is open to the superadmin's repair on the hand-written /control/ pages too (#195)."""
import pytest
from django.contrib.messages import get_messages
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces import security_settings_registry as registry
from apps.makerspaces.models import Makerspace
from tests.r2_superadmin_local.helpers import space
from tests.r2_superadmin_local.rcp_control import super_client

pytestmark = pytest.mark.django_db
SWITCH = next(setting.key for setting in registry.REGISTRY if setting.kind == registry.BOOL)
WRITES = [
    ("capability_purge", {"key": "machines.maintenance", "confirm": "machines.maintenance"},
     "makerspace.capability_purged"),
    ("security", {"action": "lock", "key": SWITCH, "enabled": "on", "note": "while paused"},
     "makerspace.security_setting_locked"),
]


@pytest.mark.parametrize("page,body,audited", WRITES)
def test_the_write_is_made_and_named_as_a_write_in_a_paused_space(page, body, audited):
    lab = space("paused-lab")
    Makerspace.objects.filter(pk=lab.pk).update(enabled_features=[], lifecycle_state="suspended")
    _root, client = super_client()
    response = client.post(reverse(f"admin:makerspaces_makerspace_{page}", args=[lab.pk]), body)
    assert response.status_code == 302
    assert not [m for m in get_messages(response.wsgi_request) if m.level_tag == "error"]
    assert AuditLog.objects.filter(action=audited, makerspace=lab).exists()
    assert AuditLog.objects.filter(action="space_control.superadmin_bypass", makerspace=lab).exists()


@pytest.mark.parametrize("page,body,audited", WRITES)
def test_a_space_that_moved_away_says_so_and_is_not_written(page, body, audited):
    import uuid

    from django.utils import timezone

    from apps.tenant_migration.models import SourceMigrationGate

    lab = space("moved-lab")
    Makerspace.objects.filter(pk=lab.pk).update(enabled_features=[])
    SourceMigrationGate.objects.create(makerspace=lab, state="migrated_out", owner_id=uuid.uuid4(),
                                       heartbeat_at=timezone.now(), lease_expires_at=timezone.now())
    _root, client = super_client()
    response = client.post(reverse(f"admin:makerspaces_makerspace_{page}", args=[lab.pk]), body)
    assert response.status_code == 302
    assert any("closed for changes" in str(m) for m in get_messages(response.wsgi_request))
    assert not AuditLog.objects.filter(action=audited).exists()


def _request_and_count(lab):
    from apps.accounts.models import User
    from apps.hardware_requests.models import HardwareRequest
    from apps.inventory.models import InventoryProduct
    from apps.operations.models import StocktakeLine, StocktakeSession

    modules = sorted({*lab.enabled_modules, "stocktake", "inventory", "hardware_requests"})
    Makerspace.objects.filter(pk=lab.pk).update(enabled_modules=modules)
    product = InventoryProduct.objects.create(makerspace=lab, name="Drill", total_quantity=5, available_quantity=5)
    person = User.objects.create_user("paused-borrower")
    pending = HardwareRequest.objects.create(
        makerspace=lab, requester=person, requester_username=person.username, status="pending_approval")
    pending.items.create(product=product, requested_quantity=1)
    session = StocktakeSession.objects.create(makerspace=lab)
    return {
        "reject": (reverse("admin:hardware_requests_hardwarerequest_review", args=[pending.pk]),
                   {"reject": "1", "reason": "no"}, lambda: HardwareRequest.objects.get(pk=pending.pk).status == "rejected"),
        "count": (reverse("admin:operations_stocktakesession_count", args=[session.pk]),
                  {"product": product.pk, "counted_quantity": 4, "condition": StocktakeLine.Condition.values[0]},
                  lambda: StocktakeLine.objects.filter(stocktake=session).exists()),
    }


@pytest.mark.parametrize("page", ["reject", "count"])
@pytest.mark.parametrize("state", ["paused", "archived"])
def test_the_request_and_count_pages_answer_for_a_closed_space(page, state):
    from django.utils import timezone

    lab = space("closed-lab")
    url, body, written = _request_and_count(lab)[page]
    changes = {"lifecycle_state": "suspended"} if state == "paused" else {"archived_at": timezone.now()}
    Makerspace.objects.filter(pk=lab.pk).update(**changes)
    _root, client = super_client()
    response = client.post(url, body)
    assert response.status_code == 302
    errors = [m for m in get_messages(response.wsgi_request) if m.level_tag == "error"]
    # Paused is open to the repair; an archived space takes no such write and says so.
    assert written() is (state == "paused") and bool(errors) is (state == "archived")
