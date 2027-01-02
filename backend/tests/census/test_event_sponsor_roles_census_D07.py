"""Event sponsor management requires browser event-management authority."""
from uuid import uuid4

import pytest
from apps.events.contributions.models_roles import EventSponsor
from django.urls import reverse
from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inventory_census_D07 import answer, clients_for
from tests.fixed_roles.helpers import staff_account
from tests.fixed_roles.test_role_access_matrix import STORED
from tests.modules.switch_matrix_helpers import live_space

from apps.audit.models import AuditLog
from tests.events.checkin_helpers import make_event
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_auth, pytest.mark.area_events]
LIST = "events-programme-admin-sponsors-list"
DETAIL = "events-programme-admin-sponsors-detail"
SPONSOR_ROLE_CASES = {(LIST, "GET"), (LIST, "POST"), (DETAIL, "GET"), (DETAIL, "PATCH"), (DETAIL, "DELETE")}


def send(client, route, method, event, sponsor):
    kwargs = {"pk": event.pk}
    if route == DETAIL:
        kwargs["sponsor_id"] = sponsor.pk
    url = reverse(route, kwargs=kwargs)
    operation_id = str(uuid4())
    if method == "GET":
        return client.get(url)
    if method == "DELETE":
        return client.delete(f"{url}?expected_version={sponsor.version}", HTTP_IDEMPOTENCY_KEY=operation_id)
    body = {"expected_version": sponsor.version if method == "PATCH" else 0,
            "operation_id": operation_id, "label": "Changed sponsor"}
    return getattr(client, method.lower())(url, body, format="json", HTTP_IDEMPOTENCY_KEY=operation_id)


@pytest.mark.parametrize("route,method", sorted(SPONSOR_ROLE_CASES))
@pytest.mark.parametrize("role", sorted(STORED))
def test_sponsor_role_and_browser_session_requirements(route, method, role):
    space = live_space("d07-sponsor-management", {"events", "member_accounts"})
    event = make_event(space)
    sponsor = EventSponsor.objects.create(event=event, makerspace=space, label="Local sponsor")
    if role == "member":
        actor = community_member(space, "sponsor-member").user
    else:
        actor = staff_account(space, "d07-sponsor-actor", role)
    clients = clients_for(actor, space)
    rows = EventSponsor.objects.filter(event=event, makerspace=space)
    before = list(rows.values())
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action__startswith="event.programme.sponsor_")

    with no_domain_writes(route_name=route):
        native = send(clients["native"], route, method, event, sponsor)
        assert answer(native) == (403, "permission_denied")
    assert list(rows.values()) == before and not audits.exists()

    if role not in {"space_manager", "event_manager"}:
        with no_domain_writes(route_name=route):
            denied = send(clients["browser"], route, method, event, sponsor)
            assert answer(denied) == (403, "permission_denied")
        assert list(rows.values()) == before and not audits.exists()
        return

    response = send(clients["browser"], route, method, event, sponsor)
    assert answer(response) == ({"POST": 201, "DELETE": 204}.get(method, 200), None)
    if method == "GET":
        item = {"id": sponsor.pk, "event_id": event.pk, "version": sponsor.version,
                "label": sponsor.label, "active": True, "track_ids": []}
        assert response.data == ({"count": 1, "next": None, "previous": None, "results": [item]}
                                 if route == LIST else item)
        assert list(rows.values()) == before and not audits.exists()
        return
    if method == "DELETE":
        assert response.data is None and not rows.exists()
        assert (audits.get().action, audits.get().target_id) == ("event.programme.sponsor_deleted", str(sponsor.pk))
        return

    saved = rows.get(label="Changed sponsor")
    expected_version = 1 if method == "POST" else sponsor.version + 1
    assert response.data == {"id": saved.pk, "event_id": event.pk, "version": expected_version,
                             "label": saved.label, "active": True, "track_ids": []}
    assert (saved.version, rows.count()) == (expected_version, 2 if method == "POST" else 1)
    entry = audits.get()
    assert (entry.action, entry.target_id) == (
        "event.programme.sponsor_created" if method == "POST" else "event.programme.sponsor_updated", str(saved.pk))
    if method == "PATCH":
        assert saved.pk == sponsor.pk
