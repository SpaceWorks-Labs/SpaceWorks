"""Both authenticated station receipt callers expose the typed conflict contract."""
import ast
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.checkin_tokens import build_lease
from apps.events.models import EventBadgePrint
from apps.events.services_station import resolve_session, STATION_COOKIE_NAME
from tests.events.preparation_inventory_r16 import EVENTS, dotted
from tests.events.test_badge_print_phases_r36_cx11a import plaintext  # noqa: F401
from tests.events.test_event_checkin_station import STATION_HEADERS
from tests.events.test_station_badge_routes_cx5 import desk as station_desk, station_settings  # noqa: F401
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("sync", [False, True], ids=["receipt-route", "station-sync"])
def test_station_changed_receipt_intent_is_409_with_identical_receipt_and_audit_state(plaintext, station_desk, sync):
    space, event, _, _, registration, credentials, client = station_desk
    receipt = {"operation_id": str(uuid4()), "registration_id": registration.pk, "stock": "a6-portrait", "role": "attendee"}
    if sync:
        _, credential, session = resolve_session(credentials["public_token"], client.cookies[STATION_COOKIE_NAME].value)
        _, token = build_lease(event, kind="station", session_id=session, station_version=credential.version)
        data = {"lease_token": token, "operations": [{"operation_id": str(uuid4()),
            "checkin_token": str(uuid4()), "reported_occurred_at": timezone.now().isoformat()}], "badge_receipts": [receipt]}
    else:
        data = {"receipts": [receipt]}
    key = "badge_receipts" if sync else "receipts"
    route = "event-check-in-station-sync" if sync else "event-check-in-station-badge-receipts"
    url = reverse(route, kwargs={"public_token": credentials["public_token"]})
    first = client.post(url, data, format="json", **STATION_HEADERS)
    assert response_pair(first) == (200, None), first.data
    result = first.data["badge_receipts"] if sync else first.data
    assert result == {"recorded": 1, "duplicates": 0}
    assert EventBadgePrint.objects.filter(event=event, method="offline" if sync else "station").count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="event_badge.printed").count() == 1
    changed = {**data, key: [{**receipt, "stock": "cr80-landscape"}]}
    before = domain_snapshot()
    cache.clear()
    with no_writes(http=True):
        denied = client.post(url, changed, format="json", **STATION_HEADERS)
    assert response_pair(denied) == (409, "operation_conflict"), denied.data
    assert domain_snapshot() == before
    assert list(EventBadgePrint.objects.filter(event=event).values_list("stock", "role")) == [("a6-portrait", "attendee")]
    assert AuditLog.objects.filter(makerspace=space, action="event_badge.printed").count() == 1


@pytest.mark.parametrize("relative,view", [
    ("views_station_badges.py", "EventStationBadgeReceiptsView"),
    ("views_checkin_station.py", "EventStationSyncView"),
])
def test_source_openapi_documents_the_typed_station_receipt_conflict(relative, view):
    tree = ast.parse((EVENTS / relative).read_text(encoding="utf-8-sig"))
    node = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == view)
    post = next(node for node in node.body if isinstance(node, ast.FunctionDef) and node.name == "post")
    schema = next(node for node in post.decorator_list if isinstance(node, ast.Call) and dotted(node.func) == "extend_schema")
    responses = next(item.value for item in schema.keywords if item.arg == "responses")
    conflict = next(value for key, value in zip(responses.keys, responses.values) if ast.literal_eval(key) == 409)
    assert dotted(conflict.func) == "OpenApiResponse"
    assert dotted(conflict.args[0]) == "ErrorSerializer"
    assert "operation_conflict" in next(ast.literal_eval(item.value) for item in conflict.keywords if item.arg == "description")
