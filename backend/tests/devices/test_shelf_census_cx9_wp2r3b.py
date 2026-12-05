"""All shelf-check operations and every declared write-field bound, with exact retained history."""
from copy import deepcopy

import pytest
from django.core.cache import cache
from django.urls import reverse
from rest_framework import serializers

from apps.audit.models import AuditLog
from apps.devices.integration_access import FEATURE_KEY, REQUIRED_MODULES
from apps.devices.models import ShelfCheck
from apps.devices.serializers_shelf import ShelfCheckWriteSerializer
from apps.inventory.models import InventoryProduct
from tests.devices.census_support_cx9_wp2r3b import ROUTES, reaches, rows, target
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.shelf_pointer.pointer_case import pointer_case

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]
SERVICE = "apps.devices.services_shelf_check."
METHODS = {operation for operation in ROUTES
           if any(reaches(operation, SERVICE + function) for function in ("locations", "history", "record", "detail"))}
EXPECTED = {("devices:admin-shelf-locations", "GET"), ("devices:admin-shelf-checks", "GET"),
            ("devices:admin-shelf-checks", "POST"), ("devices:admin-shelf-check-detail", "GET")}
BODY = {"scope_label": "Check 雪", "entries": [{"location": "Shelf A", "status": "attention", "note": "Check again 雪"}]}
KEYS = (*REQUIRED_MODULES, FEATURE_KEY)
WRITE = ShelfCheckWriteSerializer()
CHAR_FIELDS = [((), name, field.max_length) for name, field in WRITE.fields.items()
               if isinstance(field, serializers.CharField)] + [
    (("entries", 0), name, field.max_length) for name, field in WRITE.fields["entries"].child.fields.items()
    if isinstance(field, serializers.CharField)]


def post(case, body):
    return case["client"].post(reverse("devices:admin-shelf-checks", args=[case["space"].pk]), body, format="json")


def test_all_shelf_operations_and_declared_fields_have_cases():
    assert METHODS == EXPECTED
    assert set(WRITE.fields) == {"scope_label", "entries"}
    assert set(WRITE.fields["entries"].child.fields) == {"location", "status", "note"}
    assert {name for _, name, _ in CHAR_FIELDS} == {"scope_label", "location", "note"}


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("key", KEYS)
def test_every_read_and_write_hides_off_and_restores_same_retained_check(key, native):
    case = pointer_case("r3b-shelf-switch")
    case["client"] = client_for(case["manager"], case["space"], native)
    saved = post(case, BODY)
    assert response_pair(saved) == (201, None)
    pk = saved.data["id"]
    space = case["space"]
    field = "enabled_features" if "." in key else "enabled_modules"
    original = list(getattr(space, field))
    setattr(space, field, [value for value in original if value != key])
    space.save(update_fields=[field])
    cache.clear()
    before = rows()
    for operation in sorted(METHODS):
        url = target(operation, makerspace_id=space.pk, pk=pk)
        with no_domain_writes():
            response = getattr(case["client"], operation[1].lower())(url, BODY if operation[1] == "POST" else {}, format="json")
        assert response_pair(response) == (404, "not_found"), (operation, response.data)
    assert rows() == before
    setattr(space, field, original)
    space.save(update_fields=[field])
    space.resource_limit_overrides = {"shelf_checks_monthly": 1}
    space.save(update_fields=["resource_limit_overrides"])
    cache.clear()
    for operation in sorted(METHODS):
        url = target(operation, makerspace_id=space.pk, pk=pk)
        with no_domain_writes():
            response = getattr(case["client"], operation[1].lower())(url, BODY if operation[1] == "POST" else {}, format="json")
        expected = (409, "shelf_checks_monthly_quota_reached") if operation[1] == "POST" else (200, None)
        assert response_pair(response) == expected
        if operation == ("devices:admin-shelf-checks", "GET"):
            assert response.data["count"] == 1
            assert [row["id"] for row in response.data["results"]] == [pk]
            assert "entries" not in response.data["results"][0]
        elif operation[0].endswith("detail"):
            assert response.data["id"] == pk and response.data["entries"] == BODY["entries"]
        elif operation[0].endswith("locations"):
            assert response.data == [{"location": "Shelf A", "item_count": 1, "covered": False},
                                     {"location": "Shelf B", "item_count": 2, "covered": False}]
    assert rows() == before
    assert ShelfCheck.objects.count() == 1
    assert AuditLog.objects.filter(action="devices.shelf_check_saved").count() == 1


@pytest.mark.parametrize("path,name,maximum", CHAR_FIELDS)
def test_every_write_text_field_accepts_unicode_at_bound_and_refuses_next_without_writes(path, name, maximum):
    case = pointer_case("r3b-shelf-text")
    body = deepcopy(BODY)
    container = body
    for part in path:
        container = container[part]
    container[name] = "雪" * maximum
    if name == "location":
        InventoryProduct.objects.create(makerspace=case["space"], name="Long shelf", storage_location=container[name])
    response = post(case, body)
    assert response_pair(response) == (201, None)
    saved = ShelfCheck.objects.get(pk=response.data["id"])
    assert (saved.scope_label, saved.entries) == (body["scope_label"], body["entries"])
    assert AuditLog.objects.filter(action="devices.shelf_check_saved").count() == 1
    container[name] += "雪"
    before = rows()
    with no_domain_writes():
        refused = post(case, body)
    assert refused.status_code == 400
    leaf = refused.data
    for part in path:
        leaf = leaf[part]
    assert [error.code for error in leaf[name]] == ["max_length"]
    assert rows() == before


def test_every_declared_entry_count_boundary_and_unknown_or_duplicate_location_is_exact():
    case = pointer_case("r3b-shelf-count")
    field = WRITE.fields["entries"]
    maximum, minimum = field.max_length, field.min_length
    locations = ["Census 雪 " + str(index) for index in range(maximum + 1)]
    InventoryProduct.objects.bulk_create([InventoryProduct(makerspace=case["space"], name=location,
        storage_location=location) for location in locations])
    body = {"entries": [{"location": location, "status": "ok"} for location in locations[:maximum]]}
    response = post(case, body)
    assert response_pair(response) == (201, None)
    assert (response.data["ok_count"], response.data["attention_count"]) == (maximum, 0)
    assert len(ShelfCheck.objects.get(pk=response.data["id"]).entries) == maximum
    for count, code in ((minimum - 1, "min_length"), (maximum + 1, "max_length")):
        before = rows()
        with no_domain_writes():
            refused = post(case, {"entries": [{"location": location, "status": "ok"} for location in locations[:count]]})
        assert refused.status_code == 400
        assert [error.code for error in refused.data["entries"]["non_field_errors"]] == [code]
        assert rows() == before
    for entries in ([{"location": "'; DROP TABLE devices_shelfcheck;--雪", "status": "ok"}],
                    BODY["entries"] * 2):
        before = rows()
        with no_domain_writes():
            refused = post(case, {"entries": entries})
        assert response_pair(refused) == (400, "invalid_location")
        assert rows() == before
    assert ShelfCheck.objects.count() == 1
    assert AuditLog.objects.filter(action="devices.shelf_check_saved").count() == 1
