"""Shelf-check report's independent stocktake switch hides/restores history without disabling the producer."""
import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.devices.models import ShelfCheck
from apps.operations.reports_inventory_control import build_inventory_control
from tests.devices.census_support_cx9_wp2r3b import rows
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.shelf_pointer.pointer_case import pointer_case

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]


def test_stocktake_report_switch_and_producer_switch_have_independent_retained_history():
    case = pointer_case("r3b-shelf-report")
    space = case["space"]
    space.enabled_modules = sorted(set(space.enabled_modules) - {"stocktake"})
    space.save(update_fields=["enabled_modules"])
    cache.clear()
    body = {"entries": [{"location": "Shelf A", "status": "ok"},
                        {"location": "Shelf B", "status": "attention", "note": "Check 雪"}]}
    response = case["client"].post(reverse("devices:admin-shelf-checks", args=[space.pk]), body, format="json")
    assert response_pair(response) == (201, None)
    saved = ShelfCheck.objects.get(pk=response.data["id"])
    before = rows()
    with no_domain_writes():
        assert [row for row in build_inventory_control(space.pk).records if row["metric_key"] == "shelf_checks"] == []
    space.enabled_modules = sorted(set(space.enabled_modules) | {"stocktake"})
    space.save(update_fields=["enabled_modules"])
    cache.clear()
    def report():
        return [row for row in build_inventory_control(space.pk).records if row["metric_key"] == "shelf_checks"]
    with no_domain_writes():
        assert report() == [{"module_key": "stocktake", "metric_key": "shelf_checks", "dimension": "all",
            "count": 1, "quantity": 1, "rate_percent": 50.0, "last_activity_at": saved.created_at}]
    # Historical reports survive the producer being disabled; no new walk is manufactured by a read.
    space.enabled_features = [key for key in space.enabled_features if key != "machines.integrations"]
    space.save(update_fields=["enabled_features"])
    cache.clear()
    with no_domain_writes():
        assert report() == [{"module_key": "stocktake", "metric_key": "shelf_checks", "dimension": "all",
            "count": 1, "quantity": 1, "rate_percent": 50.0, "last_activity_at": saved.created_at}]
    assert rows() == before
    assert AuditLog.objects.filter(action="devices.shelf_check_saved").count() == 1
