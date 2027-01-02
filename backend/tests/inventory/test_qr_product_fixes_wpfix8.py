"""Box boundaries, duplicate writers and dangling scanner targets (decision 574)."""
import pytest
from django.db import connection
from django.db.models import QuerySet
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import Box, QrCode
from apps.inventory.models import InventoryAsset
from tests.inventory.qr_census_support_cx9_wp1r3c import peer_client, rows, world
from tests.makerspaces.test_daily_delivery_creator_races_cx7 import race
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.return_helpers import make_product, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory,
              pytest.mark.area_qr_management, pytest.mark.area_scanner]
ALIASES = ["qr-boxes", "qr-containers"]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("route", ALIASES)
@pytest.mark.parametrize("field", ["label", "location"])
def test_box_aliases_accept_exact_model_text_boundary(native, route, field):
    space, _, client, _, _, _ = world(native)
    body = {"makerspace_id": space.pk, "label": "Boundary", field: "\u03a9" * 200}
    response = client.post(reverse(route), body, format="json")
    assert response_pair(response) == (201, None)
    box = Box.objects.get(pk=response.data["id"])
    assert getattr(box, field) == body[field]
    assert QrCode.objects.filter(makerspace=space, target_type="box", target_id=box.pk).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="qr.box_created", target_id=str(box.pk)).count() == 1


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("routes", [("qr-boxes", "qr-boxes"),
    ("qr-containers", "qr-containers"), ("qr-boxes", "qr-containers")])
def test_duplicate_box_alias_writers_have_one_exact_unique_refusal(native, routes, settings):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    space, _, client, _, _, _ = world(native)
    space.resource_limit_overrides = {"boxes": None}
    space.save(update_fields=["resource_limit_overrides"])
    clients = [client, peer_client(client)]
    body = {"makerspace_id": space.pk, "label": "Same box"}
    results = race(lambda index: clients[index].post(reverse(routes[index]), body, format="json"))
    assert sorted(result.status_code for result in results) == [201, 400]
    refused = next(result for result in results if result.status_code == 400)
    assert set(refused.data) == {"label"}
    assert [error.code for error in refused.data["label"]] == ["unique"]
    box = Box.objects.get(makerspace=space, label=body["label"])
    assert QrCode.objects.filter(makerspace=space, target_type="box", target_id=box.pk).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="qr.box_created").count() == 1


@pytest.mark.parametrize("route", ALIASES)
def test_box_constraint_loser_rolls_back_savepoint_and_returns_unique(route, monkeypatch):
    space, _, client, _, _, _ = world(False)
    Box.objects.create(makerspace=space, label="Constraint collision")
    original_exists = QuerySet.exists

    def stale_precheck(queryset):
        # Model the precheck missing another writer; the real DB constraint must win.
        return False if queryset.model is Box else original_exists(queryset)

    before = rows()
    with monkeypatch.context() as stale:
        stale.setattr(QuerySet, "exists", stale_precheck)
        response = client.post(reverse(route), {
            "makerspace_id": space.pk, "label": "Constraint collision"}, format="json")
    assert response_pair(response) == (400, None)
    assert set(response.data) == {"label"}
    assert [error.code for error in response.data["label"]] == ["unique"]
    assert rows() == before
    restored = client.post(reverse(route), {"makerspace_id": space.pk, "label": "After rollback"}, format="json")
    assert response_pair(restored) == (201, None)
    assert AuditLog.objects.filter(makerspace=space, action="qr.box_created").count() == 1


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("route", ["qr-resolve", "qr-scan"])
@pytest.mark.parametrize("target_type", ["box", "product", "asset"])
def test_local_qr_cannot_expose_or_record_a_foreign_target(native, route, target_type):
    space, _, client, _, _, _ = world(native)
    away = make_space("wpfix8-foreign-qr-target")
    if target_type == "box":
        target = Box.objects.create(makerspace=away, label="Private box")
    else:
        target = make_product(away, name="Private product")
        if target_type == "asset":
            target = InventoryAsset.objects.create(makerspace=away, product=target, asset_tag="PRIVATE")
    qr = QrCode.objects.create(makerspace=space, target_type=target_type, target_id=target.pk)
    before = rows()
    response = client.post(reverse(route), {
        "makerspace_id": space.pk, "payload": qr.payload, "context": "issue"}, format="json")
    assert response_pair(response) == (404, "not_found")
    assert rows() == before
