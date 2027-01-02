"""Empty and 300-row lists: exact counts, links, identities, last page and read-only effects."""
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces.models import Makerspace
from apps.shop.models import ShopOrder
from tests.census.discovery_census_D10 import read_routes
from tests.census.adapters.d10_reads import assert_audit_count, assert_list_admitted, seed_read_boundary
from tests.census.lists_census_D10 import ADAPTERS, DEFECTS, identity, kwargs, seed, world
from tests.modules.switch_matrix_object_helpers import no_domain_writes, response_pair
from tests.census.support_census_D10 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract, pytest.mark.area_inventory,
              pytest.mark.area_public_inventory, pytest.mark.area_stocktake, pytest.mark.area_stock_transfers,
              pytest.mark.area_containers, pytest.mark.area_qr_print_batches, pytest.mark.area_bookings,
              pytest.mark.area_lending, pytest.mark.area_payments_ledger, pytest.mark.area_shop]


def parameters():
    # URL discovery supplies the operations. The adapter table supplies only data.
    found = {route.name for route in read_routes()}
    assert set(ADAPTERS) <= found, {"unmounted_adapters": sorted(set(ADAPTERS) - found)}
    for name in sorted(found & set(ADAPTERS)):
        marks = [pytest.mark.xfail(strict=True, reason=DEFECTS[name])] if name in DEFECTS else []
        yield pytest.param(name, marks=marks, id=name)


def page_url(url, page):
    parts = urlsplit(url)
    query = dict(parse_qs(parts.query, keep_blank_values=True))
    query.pop("page", None)
    if page > 1:
        query["page"] = [str(page)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query, doseq=True), ""))


@pytest.fixture(params=[False, True], ids=["web", "native"])
def list_world(request, db):
    return world(request.param)


@pytest.mark.parametrize("name", list(parameters()))
@pytest.mark.parametrize("count", [0, 300], ids=["empty", "three-hundred"])
def test_list_empty_and_large_pagination(name, count, list_world, request):
    # Auxiliary room attributes belong to this case's fixture.
    w = SimpleNamespace(**vars(list_world))
    kind = ADAPTERS[name]
    if kind == "directory":
        # Global directory: isolate its fixture from migration-seeded public sites.
        Makerspace.objects.update(public_site_enabled=False)
    expected = seed(w, kind, count, route=name)
    if kind != "directory":
        foreign_ids = seed(w, kind, 1, foreign=True, route=name)
        assert expected.isdisjoint(foreign_ids)
    url = reverse(name, kwargs=kwargs(w, name))
    seed_read_boundary(name)
    audits, before = AuditLog.objects.count(), snapshot(authenticated_read=True)
    seen, page, current = [], 1, url
    pages = max(1, (count + 23) // 24)
    while current is not None:
        cache.clear()
        with no_domain_writes():
            response = w.client.get(current)
        assert_list_admitted(response, w, name, request, before, audits)
        assert isinstance(response.data, dict), "List routes must return the pagination envelope"
        envelope = {"count", "next", "previous", "results"}
        if name == "admin-shop-orders":
            envelope.add("status_counts")  # the staff order queue also counts every status (shop/views_staff_orders.py:84)
        assert set(response.data) == envelope
        data = response.data
        if name == "admin-shop-orders":
            assert data["status_counts"] == {value: count if value == "paid" else 0 for value in ShopOrder.Status.values}
        assert data["count"] == count
        assert len(data["results"]) == min(24, max(0, count - (page-1)*24))
        assert data["next"] == (page_url("http://testserver" + url, page+1) if page < pages else None)
        assert data["previous"] == (page_url("http://testserver" + url, page-1) if page > 1 else None)
        seen.extend(identity(name, row) for row in data["results"])
        assert_audit_count(audits, route=name, offset=audits)
        current, page = data["next"], page+1
        assert page <= pages + 1, "Pagination loop or an extra page"
    assert page-1 == pages
    assert len(seen) == len(set(seen)) == count
    assert set(seen) == expected
    assert snapshot(authenticated_read=True) == before
    cache.clear()
    with no_domain_writes():
        absent = w.client.get("http://testserver" + url + "?page=" + str(pages+1))
    assert response_pair(absent) == (404, "not_found")
    assert absent.data["detail"] == "Invalid page."
    assert_audit_count(audits, route=name, offset=audits)
    assert snapshot(authenticated_read=True) == before
