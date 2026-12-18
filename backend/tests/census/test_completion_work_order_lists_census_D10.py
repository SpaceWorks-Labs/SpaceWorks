"""Work-order list pagination: retain the exact oracle under a narrow source defect pin."""
import pytest
from django.core.cache import cache

from apps.audit.models import AuditLog
from apps.maintenance.models import WorkOrder
from tests.census.adapters.d10_completion_routes import concrete_path, family_routes
from tests.census.adapters.d10_factory import seeded_world
from tests.census.support_census_D10 import snapshot
from tests.census.test_lists_census_D10 import page_url
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import no_domain_writes, response_pair
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines, pytest.mark.area_inventory, pytest.mark.area_bookings]
ROUTES = tuple(r for r in family_routes("apps.maintenance.views_work_orders") if r.method == "GET")


class WorkOrderPaginationError(AssertionError):
    """Only the exact successful, unchanged-row unpaginated list may xfail."""


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("route", ROUTES, ids=lambda r: r.key)
@pytest.mark.parametrize("count", [0, 300], ids=["empty", "three-hundred"])
def test_work_order_lists_empty_and_three_hundred(native, route, count):
    w = seeded_world(native)
    rows = WorkOrder.objects.bulk_create([WorkOrder(makerspace=w.space, subject_type="inventory_product",
        product=w.objects["product"], title=f"D10 order {i:03d}") for i in range(count)])
    expected = {row.pk for row in rows}
    foreign = live_space("d10-wo-list-foreign", MODULE_KEYS)
    WorkOrder.objects.create(makerspace=foreign, subject_type="inventory_product",
                              product=make_product(foreign), title="Foreign order")
    url = concrete_path(route, w.space)
    before, audits = snapshot(authenticated_read=True), AuditLog.objects.count()
    pages, current, seen, page = max(1, (count + 23) // 24), url, [], 1
    while current is not None:
        cache.clear()
        with no_domain_writes():
            response = w.client.get(current)
        assert response_pair(response) == (200, None)
        assert snapshot(authenticated_read=True) == before
        assert AuditLog.objects.count() == audits
        if isinstance(response.data, list):
            # Do not xfail auth, unexpected statuses, foreign rows, duplicates or
            # mutations. This exact source-identified defect alone is pinned.
            assert len(response.data) == count
            assert len({row["id"] for row in response.data}) == count
            assert {row["id"] for row in response.data} == expected
            assert {row["status"] for row in response.data} == ({"open"} if count else set())
            raise WorkOrderPaginationError("Expected the 24-row pagination envelope; got the full work-order array")
        data = response.data
        assert set(data) == {"count", "next", "previous", "results", "status_counts"}
        # views_work_orders.get adds the queue's per-status tally to the page envelope; every order here is open.
        assert data["status_counts"] == {**dict.fromkeys(WorkOrder.Status.values, 0), "open": count}
        assert data["count"] == count
        assert len(data["results"]) == min(24, max(0, count - (page - 1) * 24))
        assert data["next"] == (page_url("http://testserver" + url, page + 1) if page < pages else None)
        assert data["previous"] == (page_url("http://testserver" + url, page - 1) if page > 1 else None)
        seen.extend(row["id"] for row in data["results"])
        current, page = data["next"], page + 1
        assert page <= pages + 1
    assert page - 1 == pages
    assert len(seen) == len(set(seen)) == count
    assert set(seen) == expected
    cache.clear()
    with no_domain_writes():
        past_end = w.client.get(url + "?page=" + str(pages + 1))
    assert response_pair(past_end) == (404, "not_found")
    assert past_end.data == {"detail": "Invalid page.", "code": "not_found"}
    assert snapshot(authenticated_read=True) == before
    assert AuditLog.objects.count() == audits
