"""FLOW-GUARD (decision 1123): QR revoke / rebind / print x every QR state (active, revoked, external label).

Contracts read from ``boxes/services.py`` and ``boxes/rebind.py``: revoking is one-way and typed (a second revoke is
a 400, never a silent success), a revoked code cannot be rebound, every change audits, and a manager of another space
gets the identical 404 while a plain member is refused.
"""
import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from tests.fixed_roles.helpers import staff_account
from tests.inventory.test_tracking_conversion_invflows import world
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory]
STATES = ("active", "revoked", "external_source")


def qr_world(state):
    slug = f"fg-qr-{state}".replace("_", "-")
    space, _actor, client, product = world(False, slug=slug)
    extra = {"source": "external", "external_value": f"EXT-{state}"} if state == "external_source" else {}
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk, **extra)
    if state == "revoked":
        qr.status, qr.revoked_at = QrCode.Status.REVOKED, timezone.now()
        qr.save(update_fields=["status", "revoked_at"])
    return space, client, product, qr


def revoke(client, qr):
    return client.post(reverse("qr-revoke", args=[qr.pk]), {}, format="json")


@pytest.mark.parametrize("state", STATES)
def test_revoking_is_one_way_typed_and_audited(state):
    _, client, _, qr = qr_world(state)
    response = revoke(client, qr)
    qr.refresh_from_db()
    if state == "revoked":
        assert response.status_code == 400, response.status_code
        assert AuditLog.objects.filter(action="qr.revoked", target_id=str(qr.pk)).count() == 0
    else:
        assert response.status_code == 200, (state, response.status_code, response.data)
        assert qr.status == QrCode.Status.REVOKED and qr.revoked_at is not None
        assert AuditLog.objects.filter(action="qr.revoked", target_id=str(qr.pk)).count() == 1
        assert revoke(client, qr).status_code == 400  # second revoke of the same code is refused, not repeated


@pytest.mark.parametrize("state", ("active", "revoked"))
def test_rebinding_needs_an_active_code_and_never_changes_a_revoked_one(state):
    space, client, product, qr = qr_world(state)
    other = make_product(space, name=f"Other-{state}")
    response = client.post(reverse("qr-rebind-target", args=[qr.pk]),
                           {"target_type": "product", "target_id": other.pk}, format="json")
    qr.refresh_from_db()
    if state == "revoked":
        assert response.status_code == 400, response.status_code
        assert qr.target_id == product.pk and qr.status == QrCode.Status.REVOKED
    else:
        assert response.status_code == 200, (response.status_code, response.data)
        assert qr.target_id == other.pk and qr.status == QrCode.Status.ACTIVE


@pytest.mark.parametrize("state", ("active", "external_source"))
def test_printing_a_label_changes_nothing(state):
    _, client, _, qr = qr_world(state)
    before = (qr.status, qr.target_id, qr.payload, AuditLog.objects.count())
    response = client.get(reverse("qr-print", args=[qr.pk]))
    qr.refresh_from_db()
    assert response.status_code == 200 and response.data["svg"]
    assert (qr.status, qr.target_id, qr.payload, AuditLog.objects.count()) == before


@pytest.mark.parametrize("state", STATES)
def test_another_spaces_manager_gets_404_and_a_member_is_refused_in_every_state(state):
    space, _, _, qr = qr_world(state)
    foreign = live_space(f"fg-qr-foreign-{state}".replace("_", "-"), MODULE_KEYS)
    outsider = staff_account(foreign, f"fg-qr-out-{state}", "inventory_manager")
    assert revoke(client_for(outsider, foreign, False), qr).status_code == 404
    member = staff_account(space, f"fg-qr-mem-{state}", "member")
    assert revoke(client_for(member, space, False), qr).status_code == 404  # decisions 733/1145
    assert QrCode.objects.get(pk=qr.pk).status == qr.status
