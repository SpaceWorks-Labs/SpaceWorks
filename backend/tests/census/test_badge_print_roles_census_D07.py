"""The online badge desk and receipt writer require live event check-in authority."""
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import EventBadgePrint
from apps.makerspaces.models import Makerspace
from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inventory_census_D07 import MISSING, answer, clients_for
from tests.fixed_roles.helpers import staff_account
from tests.fixed_roles.test_role_access_matrix import STORED
from tests.parity_0120.e_b2.helpers import live_event
from tests.parity_0120.e_b2.test_roster_station import _roster_world
from tests.rbac_f6_helpers import community_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_auth, pytest.mark.area_events]
DESK = "admin-event-badge-desk"
RECEIPTS = "admin-event-badge-print-receipts"
BADGE_PRINT_ROLE_CASES = {(DESK, "GET"), (DESK, "POST"), (RECEIPTS, "POST")}
CHECK_IN_ROLES = {"space_manager", "event_manager"}
REFUSAL = (403, "permission_denied")


def badge_request(client, route, verb, event_id, registration, operation_id):
    url = reverse(route, args=[event_id])
    if route == DESK and verb == "GET":
        return client.get(url, {"registration_id": registration.pk})
    if route == DESK:
        return client.post(url, {"checkin_token": str(registration.checkin_token)}, format="json")
    return client.post(url, {"receipts": [{"operation_id": str(operation_id),
                                         "registration_id": registration.pk}]}, format="json")


@pytest.mark.parametrize("role", sorted(STORED))
@pytest.mark.parametrize("transport", ["browser", "native"])
@pytest.mark.parametrize(("route", "verb"), sorted(BADGE_PRINT_ROLE_CASES))
def test_badge_printing_requires_local_check_in_authority(role, transport, route, verb):
    space, event, _manager, registration = _roster_world("d07-badge-print")
    _other_space, foreign, _other_manager = live_event("d07-badge-foreign")
    actor = (community_member(space, "d07-badge-member").user if role == "member"
             else staff_account(space, "d07-badge-actor", role))
    client = clients_for(actor, space)[transport]
    operation_id = uuid4()
    receipts = EventBadgePrint.objects.filter(operation_id=operation_id)
    audits = AuditLog.objects.filter(actor=actor, action="event_badge.printed")

    def call(event_id):
        return badge_request(client, route, verb, event_id, registration, operation_id)

    with no_domain_writes(route_name=route):
        missing = call(MISSING)
        concealed = call(foreign.pk)
        assert answer(missing) == answer(concealed) == REFUSAL
        assert missing.data == concealed.data
        if role not in CHECK_IN_ROLES:
            local = call(event.pk)
            assert answer(local) == REFUSAL, local.data

    assert not receipts.exists() and not audits.exists()
    if role not in CHECK_IN_ROLES:
        return

    response = call(event.pk)
    assert answer(response) == (200, None), response.data
    if route == DESK:
        assert response.data["event"]["id"] == event.pk
        assert response.data["badge"]["registration_id"] == registration.pk
        # A scanned code prints only what the design prints, so the card itself is not named.
        assert (response.data["badge"]["card_id"] is None) == (verb == "POST")
        assert response["Cache-Control"] == "private, no-store"
        assert not receipts.exists() and not audits.exists()
    else:
        assert response.data == {"recorded": 1, "duplicates": 0}
        row = receipts.get()
        assert (row.makerspace_id, row.event_id, row.registration_id, row.actor_id, row.method) == (
            space.pk, event.pk, registration.pk, actor.pk, "desk",
        )
        assert audits.get().target_id == str(event.pk)

    if transport == "browser":
        Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
        with no_domain_writes(route_name=route):
            archived, missing_after_archive = call(event.pk), call(MISSING)
            assert answer(archived) == answer(missing_after_archive) == REFUSAL
            assert archived.data == missing_after_archive.data
