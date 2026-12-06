"""RECOVER-LEND (decision 1217): QR cells CITE-AUDIT left uncovered.

* qr-boxes / qr-containers (one view behind two URLs) x every catalogue role: MANAGE_QR decides.
* qr-resolve / qr-scan on an EXTERNAL label (printed outside SpaceWorks): matched by its raw value inside the
  scanning space only; the same value in another space is a different, invisible label.
"""
import pytest
from django.urls import reverse

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.boxes.models import Box, QrCode, QrScanEvent
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.test_edit_role_matrix_invflows import may_act
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_qr_management]
ROLES = [pytest.param(role, id=role.slug) for role in ROLE_CATALOG]
NATIVE = pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
VALUE = "Legacy-UUID-7f3a"


@NATIVE
@pytest.mark.parametrize("name", ["qr-boxes", "qr-containers"])
@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_to_create_a_qr_box(role, name, native):
    space = live_space(f"rcl-box-{role.slug}"[:40], MODULE_KEYS)
    actor = staff_account(space, f"rcl-box-actor-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    body = {"makerspace_id": space.pk, "label": "Bench bin"}
    before, audits = snapshot(), AuditLog.objects.count()
    response = client.post(reverse(name), body, format="json")
    if may_act(role, rbac.Action.MANAGE_QR):
        assert response.status_code == 201, (role.slug, response.data)
        box = Box.objects.get(pk=response.data["id"])
        assert (box.makerspace_id, box.label) == (space.pk, "Bench bin")
        qr = QrCode.objects.get(target_type="box", target_id=box.pk)
        assert (qr.makerspace_id, qr.payload, qr.created_by_id) == (space.pk, box.code, actor.pk)
        assert [a for a in AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]
                if a != "notification.intent_created"] == ["qr.box_created"]
        return
    # Decision 593 (05c5a2b99): every catalogue role but Member is STANDING staff here, so lacking MANAGE_QR is a 403;
    # a web member has no standing and gets the concealment 404, and a native member grant stops at the route gate.
    expected = (404, "not_found") if role.slug == "member" and not native else (403, "permission_denied")
    assert response_pair(response) == expected, (role.slug, response.data)
    assert snapshot() == before


def _external(space, product, value=VALUE):
    return QrCode.objects.create(makerspace=space, source=QrCode.Source.EXTERNAL, external_value=value,
                                 target_type=QrCode.TargetType.PRODUCT, target_id=product.pk)


def _manager(space, name):
    return client_for(staff_account(space, name, "space_manager"), space, False)


def test_resolve_matches_an_external_label_by_raw_value_inside_its_own_space_only():
    space, other = live_space("rcl-ext-resolve", MODULE_KEYS), live_space("rcl-ext-resolve-away", MODULE_KEYS)
    home_product, away_product, only_away = make_product(space), make_product(other), make_product(other, name="Away only")
    home_qr, away_qr = _external(space, home_product), _external(other, away_product)
    _external(other, only_away, value="Only-in-the-other-space")
    client = _manager(space, "rcl-ext-resolve-sm")
    url = reverse("qr-resolve")
    scans = QrScanEvent.objects.count()
    padded = client.post(url, {"makerspace_id": space.pk, "payload": f"  {VALUE}  "}, format="json")
    assert padded.status_code == 200 and padded.data["qr"]["id"] == home_qr.pk != away_qr.pk
    assert QrScanEvent.objects.count() == scans + 1
    event = QrScanEvent.objects.get(qr_code=home_qr)
    assert (event.makerspace_id, event.context) == (space.pk, "scanner_lookup")
    before = snapshot()
    foreign = client.post(url, {"makerspace_id": space.pk, "payload": "Only-in-the-other-space"}, format="json")
    unknown = client.post(url, {"makerspace_id": space.pk, "payload": "Never-printed"}, format="json")
    assert response_pair(foreign) == response_pair(unknown) == (404, "not_found")
    assert foreign.data == unknown.data and snapshot() == before


def test_scan_records_an_external_label_scan_in_its_own_space_and_never_the_foreign_one():
    space, other = live_space("rcl-ext-scan", MODULE_KEYS), live_space("rcl-ext-scan-away", MODULE_KEYS)
    home_qr, away_qr = _external(space, make_product(space)), _external(other, make_product(other))
    client = _manager(space, "rcl-ext-scan-sm")
    url = reverse("qr-scan")
    body = {"makerspace_id": space.pk, "payload": VALUE, "context": "inventory_check"}
    response = client.post(url, body, format="json")
    assert response.status_code == 201, response.data
    assert response.data["qr"]["id"] == home_qr.pk
    event = QrScanEvent.objects.get(qr_code=home_qr)
    assert (event.makerspace_id, event.context) == (space.pk, "inventory_check")
    assert not QrScanEvent.objects.filter(qr_code=away_qr).exists()
    before = snapshot()
    refused = client.post(url, {**body, "payload": "Never-printed"}, format="json")
    assert response_pair(refused) == (404, "not_found") and snapshot() == before
