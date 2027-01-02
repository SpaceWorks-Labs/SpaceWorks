"""Physical integer bounds must be API field errors, never database overflows."""
import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.inventory.availability_types import MAX_STOCK_QUANTITY
from apps.operations.models import StocktakeLine, StocktakePolicy, StocktakeSchedule
from apps.operations.serializers_stocktake import StocktakeLineInputSerializer, StocktakeScanInputSerializer
from apps.operations.views_stocktake_discipline import PolicySerializer, ScheduleSerializer
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import send, snapshot
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_stocktake, pytest.mark.area_inventory]
BOUNDS = {"counted_quantity": (StocktakeLine, StocktakeLineInputSerializer),
          "interval_days": (StocktakeSchedule, ScheduleSerializer),
          "variance_threshold": (StocktakePolicy, PolicySerializer)}


def maximum_allowed(model, field):
    if field == "counted_quantity":
        return MAX_STOCK_QUANTITY
    if field == "interval_days":
        return 3650  # ten years; the column itself could hold far more
    return connection.ops.integer_field_range(model._meta.get_field(field).get_internal_type())[1]


def test_every_stocktake_count_or_schedule_integer_has_a_physical_bound_case():
    from rest_framework import serializers
    real = {name for kind in (StocktakeLineInputSerializer, ScheduleSerializer, PolicySerializer)
            for name, field in kind().fields.items() if isinstance(field, serializers.IntegerField)
            and not field.read_only and not name.endswith("_id")}
    assert real == set(BOUNDS)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("field", tuple(BOUNDS))
def test_maximum_allowed_count_or_schedule_integer_is_accepted(native, field):
    space, client, objects = object_world(native)
    model, _serializer = BOUNDS[field]
    maximum = maximum_allowed(model, field)
    product = make_product(space)
    if field == "counted_quantity":
        name, pk = "stocktake-count-lines", objects["stocktake"].pk
        body = {"product_id": product.pk, field: maximum}
    elif field == "interval_days":
        name, pk = "stocktake-schedules", space.pk
        body = {"name": "Long interval", "next_due": str(timezone.localdate()), field: maximum}
    else:
        name, pk = "stocktake-policy", space.pk
        body = {"blind_default": True, field: maximum}
    response = send(client, "PUT" if field == "variance_threshold" else "POST", reverse(name, args=[pk]), body)
    assert response_pair(response) == (200 if field == "variance_threshold" else 201, None)
    stored = model.objects.get(makerspace=space) if field == "variance_threshold" else model.objects.get(pk=response.data["id"])
    assert getattr(stored, field) == maximum


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("field", [
    "counted_quantity",
    "interval_days",
    "variance_threshold",
])
def test_first_out_of_range_integer_is_an_exact_field_refusal_without_writes(native, field):
    space, client, objects = object_world(native)
    model, _serializer = BOUNDS[field]
    maximum = maximum_allowed(model, field)
    product = make_product(space)
    if field == "counted_quantity":
        name, pk = "stocktake-count-lines", objects["stocktake"].pk
        body = {"product_id": product.pk, field: maximum + 1}
    elif field == "interval_days":
        name, pk = "stocktake-schedules", space.pk
        body = {"name": "Overflow", "next_due": str(timezone.localdate()), field: maximum + 1}
    else:
        StocktakePolicy.objects.create(makerspace=space)
        name, pk = "stocktake-policy", space.pk
        body = {"blind_default": True, field: maximum + 1}
    before = snapshot()
    with no_domain_writes():
        response = send(client, "PUT" if field == "variance_threshold" else "POST", reverse(name, args=[pk]), body)
    assert response.status_code == 400
    assert response.data == {field: ["Ensure this value is less than or equal to {limit}.".format(limit=maximum)]}
    assert [error.code for error in response.data[field]] == ["max_value"]
    assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_scan_payload_bound_is_derived_from_the_real_serializer(native):
    _, client, objects = object_world(native)
    field = StocktakeScanInputSerializer().fields["payload"]
    assert field.max_length == 64
    before = snapshot()
    with no_domain_writes():
        response = send(client, "POST", reverse("stocktake-resolve-scan", args=[objects["stocktake"].pk]),
                        {"payload": "x" * (field.max_length + 1)})
    assert response.status_code == 400
    assert response.data == {"payload": ["Ensure this field has no more than 64 characters."]}
    assert snapshot() == before
