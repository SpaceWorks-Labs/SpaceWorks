"""Serializer registries are the census for editable buckets and fixed input bounds."""
from itertools import product as cartesian

import pytest
from django.urls import reverse
from rest_framework import serializers

from apps.audit.models import AuditLog
from apps.admin_api.serializers_inventory_assets import InventoryQuantityAdjustmentSerializer
from apps.admin_api.serializers_inventory_products import (
    CREATE_PROTECTED_BUCKET_FIELDS, QUANTITY_BUCKET_FIELDS,
    InventoryProductAdminCreateSerializer, InventoryProductAdminUpdateSerializer,
)
from apps.inventory import availability
from apps.inventory.models import InventoryProduct
from apps.operations.models import InventoryAdjustment
from tests.modules.switch_matrix_object_helpers import object_world, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send, snapshot
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_protected_create_or_update_bucket_is_refused_without_rows_or_audit(native):
    space, client, _ = object_world(native)
    product = make_product(space)
    create_fields = InventoryProductAdminCreateSerializer().fields
    update_fields = InventoryProductAdminUpdateSerializer().fields
    # Independent database census: newly added quantity fields cannot evade this
    # boundary by being omitted from the serializer's protected-field constants.
    quantities = {field.name for field in InventoryProduct._meta.fields if field.name.endswith("_quantity")}
    assert quantities == set(QUANTITY_BUCKET_FIELDS) | {"needs_fix_quantity", "reorder_quantity"}
    assert set(CREATE_PROTECTED_BUCKET_FIELDS) == set(QUANTITY_BUCKET_FIELDS) - {"total_quantity", "available_quantity"}
    assert all(update_fields[name].read_only for name in QUANTITY_BUCKET_FIELDS)
    assert create_fields["needs_fix_quantity"].read_only and update_fields["needs_fix_quantity"].read_only
    for method, fields, message in (("POST", CREATE_PROTECTED_BUCKET_FIELDS, "Use the quantity adjustment workflow after creation."),
                                   ("PATCH", QUANTITY_BUCKET_FIELDS, "Use the quantity adjustment workflow.")):
        url = reverse("admin-inventory", args=[space.pk]) if method == "POST" else reverse("admin-inventory-detail", args=[product.pk])
        for field in fields:
            before = snapshot()
            body = {"name": "Rejected", field: 0} if method == "POST" else {field: 0}
            with no_domain_writes():
                response = send(client, method, url, body)
            assert response.status_code == 400
            assert response.data == {field: [message]}
            assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_declared_text_length_bound_is_enforced_on_create_and_update(native):
    space, client, _ = object_world(native)
    product = make_product(space)
    for method, serializer in (("POST", InventoryProductAdminCreateSerializer), ("PATCH", InventoryProductAdminUpdateSerializer)):
        fields = serializer().fields
        bounded = {name: field for name, field in fields.items()
                   if isinstance(field, serializers.CharField) and field.max_length is not None and not field.read_only}
        assert {"name", "manufacturer", "model", "sku", "barcode", "supplier", "borrowing_terms"} <= set(bounded)
        url = reverse("admin-inventory", args=[space.pk]) if method == "POST" else reverse("admin-inventory-detail", args=[product.pk])
        for name, field in bounded.items():
            # Currency/unit codes have additional semantic checks. The overlong
            # value must still fail the declared field bound before those checks.
            before = snapshot()
            body = {"name": "Rejected", name: "x" * (field.max_length + 1)}
            with no_domain_writes():
                response = send(client, method, url, body)
            assert response.status_code == 400
            assert response.data == {name: ["Ensure this field has no more than {limit} characters.".format(limit=field.max_length)]}
            assert snapshot() == before


def test_every_quantity_adjustment_delta_combination_has_exact_buckets_receipt_and_audit():
    space, _, _ = object_world(False)
    from apps.accounts.models import User
    actor = User.objects.get(username="sx-real-object-manager")
    product = make_product(space, total_quantity=12, available_quantity=2, reserved_quantity=2,
                           issued_quantity=2, damaged_quantity=2, lost_quantity=2, needs_fix_quantity=2)
    fields = InventoryQuantityAdjustmentSerializer().fields
    deltas = tuple(name for name, field in fields.items() if isinstance(field, serializers.IntegerField) and name.startswith("delta_"))
    assert set(deltas) == {"delta_available", "delta_damaged", "delta_lost"}
    for values in cartesian((-3, -2, 0, 1), repeat=len(deltas)):
        with rolled_back():
            product.refresh_from_db()
            data = dict(zip(deltas, values))
            before, audits = snapshot(), AuditLog.objects.count()
            if min(values) < -2:
                with pytest.raises(availability.InsufficientStock) as refused:
                    availability.adjust_quantities(product, **data, reason="Count 工具", actor=actor)
                assert str(refused.value) == "Quantity adjustment cannot make a bucket negative."
                assert snapshot() == before
                continue
            result = availability.adjust_quantities(product, **data, reason="Count 工具", actor=actor)
            assert {name: getattr(result, name.removeprefix("delta_") + "_quantity") for name in deltas} == {
                name: 2 + data[name] for name in deltas}
            assert (result.reserved_quantity, result.issued_quantity, result.needs_fix_quantity) == (2, 2, 2)
            assert result.total_quantity == 12 + sum(values)
            receipt = InventoryAdjustment.objects.get(product=product)
            assert tuple(getattr(receipt, name) for name in deltas) == values
            assert (receipt.makerspace_id, receipt.created_by_id, receipt.reason) == (space.pk, actor.pk, "Count 工具")
            rows = AuditLog.objects.order_by("pk")[audits:]
            assert list(rows.values_list("action", flat=True)) == ["inventory.quantity_adjusted"]
            assert rows[0].meta == {**data, "reason": "Count 工具"}
