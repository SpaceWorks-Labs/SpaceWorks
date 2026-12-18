"""Both incident list consumers: empty/300, exact pagination, tenant/owner isolation."""
import pytest
from django.core.cache import cache

from apps.audit.models import AuditLog
from apps.maintenance.incidents.models import Incident
from tests.accounts.account_factories import make_staff
from tests.census.adapters.d10_completion_routes import INCIDENT_OWNER, concrete_path, family_routes
from tests.census.discovery_census_D10 import choices
from tests.census.support_census_D10 import snapshot
from tests.census.test_completion_incidents_census_D10 import incident_world  # noqa: F401
from tests.census.test_lists_census_D10 import page_url
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import no_domain_writes, response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_machines,
              pytest.mark.area_events, pytest.mark.area_bookings, pytest.mark.area_staff_admin]
ROUTES = tuple(route for route in family_routes(INCIDENT_OWNER) if route.method == "GET"
               and route.view_cls.__name__ in {"IncidentListView", "MemberIncidentView"})


@pytest.mark.parametrize("route", ROUTES, ids=lambda r: r.key)
@pytest.mark.parametrize("count", [0, 300], ids=["empty", "three-hundred"])
def test_incident_lists_empty_and_three_hundred(incident_world, route, count):
    w = incident_world
    states = choices(Incident)
    # ScopedPiiManager correctly refuses bulk_create. Normal save keeps encryption
    # key preparation and the mapped-write fence intact, even for blank PII.
    rows = [Incident.objects.create(makerspace=w.space, reporter=w.actor,
            title=f"D10 incident {i:03d}", status=states[i % len(states)]) for i in range(count)]
    expected = {row.pk: row.status for row in rows}
    foreign = live_space("d10-incident-list-foreign", MODULE_KEYS)
    Incident.objects.create(makerspace=foreign, reporter=w.actor, title="Foreign incident")
    if route.view_cls.__name__ == "MemberIncidentView":
        other = make_staff(w.space, username="d10-incident-other-reporter")
        Incident.objects.create(makerspace=w.space, reporter=other, title="Another person's incident")
    url = concrete_path(route, w.space)
    before, audits = snapshot(authenticated_read=True), AuditLog.objects.count()
    pages = max(1, (count + 23) // 24)
    current, seen, page = url, [], 1
    while current is not None:
        cache.clear()
        with no_domain_writes():
            response = w.client.get(current)
        assert response_pair(response) == (200, None)
        data = response.data
        assert set(data) == {"count", "next", "previous", "results"}
        assert data["count"] == count
        assert len(data["results"]) == min(24, max(0, count - (page - 1) * 24))
        assert data["next"] == (page_url("http://testserver" + url, page + 1) if page < pages else None)
        assert data["previous"] == (page_url("http://testserver" + url, page - 1) if page > 1 else None)
        for row in data["results"]:
            assert row["id"] in expected
            assert row["status"] == expected[row["id"]]
            if route.view_cls.__name__ == "MemberIncidentView":
                assert not {"triaged_by", "resolution_note", "involved_note", "sponsor_user", "actions"} & set(row)
        seen.extend(row["id"] for row in data["results"])
        current, page = data["next"], page + 1
        assert page <= pages + 1
    assert page - 1 == pages
    assert len(seen) == len(set(seen)) == count
    assert set(seen) == set(expected)
    assert AuditLog.objects.count() == audits
    assert snapshot(authenticated_read=True) == before
    cache.clear()
    with no_domain_writes():
        past_end = w.client.get(url + "?page=" + str(pages + 1))
    assert response_pair(past_end) == (404, "not_found")
    assert past_end.data == {"detail": "Invalid page.", "code": "not_found"}
    assert AuditLog.objects.count() == audits
    assert snapshot(authenticated_read=True) == before
