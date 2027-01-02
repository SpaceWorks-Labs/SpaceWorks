"""F1 (backend-B24): stock moves between two spaces while row-level security is enforced."""
import pytest
from django.db import connection, transaction
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import Box
from apps.inventory.models import InventoryProduct
from apps.operations.models import InventoryAdjustment
from apps.tenant_rls.context import tenant_context
from apps.tenant_rls.role_contract import statement_mode
from tests.events.test_event_series_collaboration import client_for
from tests.inventory.transfer_quota_helpers_cx7 import payload, transfer_world
from tests.r2_superadmin_local.helpers import superadmin
from tests.return_helpers import authenticated_client, make_space
from tests.fixed_roles.helpers import staff_account

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_stock_transfers]


@pytest.fixture
def world(probe):
    assert not probe.failed
    assert statement_mode(connection) == "enforce"
    return transfer_world(cross=True)


def move(source, body):
    caller = authenticated_client(superadmin("b24-transfer-root"))
    return caller.post(reverse("stock-transfers", kwargs={"makerspace_id": source.pk}), body, format="json")


def test_a_transfer_inside_an_open_transaction_credits_the_destination(world):
    """The source's settings are already on the transaction when the transfer binds the two spaces."""
    from apps.operations.services_transfers import apply_stock_transfer
    source, destination, row, boxes = world
    root = superadmin("b24-transfer-atomic")
    with tenant_context(source.pk), transaction.atomic():
        assert not Box.objects.filter(makerspace=destination).exists()
        apply_stock_transfer(root, source, payload(row, boxes[0]))
        assert InventoryProduct.objects.filter(name=row.name).count() == 1  # the source alone is visible again
    assert InventoryProduct.objects.get(makerspace=destination, name=row.name).available_quantity == 1


@pytest.mark.parametrize("container", [True, False])
def test_a_cross_space_transfer_credits_the_destination(world, container):
    source, destination, row, boxes = world
    body = payload(row, boxes[0])
    if not container:
        body["destination_container_id"] = None
    response = move(source, body)

    assert response.status_code == 201, response.content
    credited = InventoryProduct.objects.get(makerspace=destination, name=row.name)
    assert credited.available_quantity == 1
    assert InventoryAdjustment.objects.filter(makerspace=destination, product=credited).count() == 1
    assert AuditLog.objects.filter(makerspace=destination, action="stock_transfer.received").count() == 1


def test_a_container_of_a_third_space_is_refused(world):
    source, destination, row, boxes = world
    body = payload(row, boxes[0])
    body["destination_container_id"] = Box.objects.create(makerspace=make_space("b24-third"), label="Third").pk
    response = move(source, body)
    assert response.status_code == 400
    assert not InventoryProduct.objects.filter(makerspace=destination).exists()


def test_destination_staff_read_the_transfer_they_received(world):
    source, destination, row, boxes = world
    pk = move(source, payload(row, boxes[0])).json()["id"]
    url = reverse("stock-transfer-detail", kwargs={"pk": pk})

    receiver = staff_account(destination, "b24-receiver", "inventory_manager")
    response = client_for(receiver).get(url)
    assert response.status_code == 200, response.content
    assert [line["product"] for line in response.json()["lines"]] == [row.pk]

    stranger = staff_account(make_space("b24-stranger"), "b24-stranger", "inventory_manager")
    assert client_for(stranger).get(url).status_code == 404
