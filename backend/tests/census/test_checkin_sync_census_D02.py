"""Offline check-in sync keyed per item by operation_id.

services_checkin_sync._process (line ~148-152): an EventCheckInEvent already
holding the operation_id answers ``duplicate_operation`` and changes nothing;
operation UUIDs are global, so the outcome is deliberately uniform and never
compares the earlier item (lines ~182-185: "reveals no cross-tenant row").
Round 8 keeps that cross-tenant privacy requirement, but decision 595(1)
requires a typed conflict for changed intent in this same admitted local source.
Every sync call writes one ``event.checkin_sync_processed`` summary audit by
design ("No-op outcomes still write a summary") - asserted as exactly one row
with the exact duplicate outcome count; every other table is unchanged.
"""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import EventCheckInEvent, EventRegistration
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.events.checkin_helpers import client_for, make_event, make_member, make_space, make_staff, register

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_audit]
CASES = {"apps.events.views_checkin_offline.EventOfflineSyncView:POST": ("same", "changed")}


def _synced():
    space = make_space()
    space.enabled_features = [*space.enabled_features, "events.offline_checkin"]
    space.save(update_fields=["enabled_features"])
    event = make_event(space)
    first_row, other_row = (register(event, make_member(space, f"d02-sync-{i}")) for i in range(2))
    client = client_for(make_staff(space))
    roster_response = client.get(reverse("admin-event-check-in-offline-roster", kwargs={"pk": event.pk}))
    assert (roster_response.status_code, roster_response.data.get("code")) == (200, None)
    roster = roster_response.data
    url = reverse("admin-event-check-in-offline-sync", kwargs={"pk": event.pk})
    item = {"operation_id": str(uuid4()), "checkin_token": str(first_row.checkin_token),
            "reported_occurred_at": roster["issued_at"]}
    body = {"lease_token": roster["lease_token"], "operations": [item]}
    first = client.post(url, body, format="json")
    assert (first.status_code, first.data.get("code")) == (200, None), first.data
    [result] = first.data["results"]
    assert (str(result["operation_id"]), result["outcome"], result["registration_id"]) == (
        item["operation_id"], "applied", first_row.pk)
    assert EventCheckInEvent.objects.filter(operation_id=item["operation_id"]).count() == 1
    return client, url, body, item, other_row


def _summary_only(client, url, body, item):
    before = effects()
    audits = AuditLog.objects.count()
    retry = client.post(url, body, format="json")
    assert (retry.status_code, [{**row, "operation_id": str(row["operation_id"])} for row in retry.data["results"]]) == (
        200, [{"operation_id": item["operation_id"], "outcome": "duplicate_operation"}])
    rows = list(AuditLog.objects.order_by("pk")[audits:].values("action", "meta__operation_count", "meta__outcomes"))
    assert rows == [{"action": "event.checkin_sync_processed", "meta__operation_count": 1,
                     "meta__outcomes": {"duplicate_operation": 1}}]
    after = effects()
    assert {k: v for k, v in after.items() if k != "audit.AuditLog"} == {
        k: v for k, v in before.items() if k != "audit.AuditLog"}
    assert after.callbacks == before.callbacks
    assert EventCheckInEvent.objects.filter(operation_id=item["operation_id"]).count() == 1


def test_offline_sync_retry_is_a_duplicate_operation_with_one_check_in():
    client, url, body, item, _other = _synced()
    _summary_only(client, url, body, item)
    assert EventCheckInEvent.objects.filter(operation_id=item["operation_id"]).count() == 1


@pytest.mark.xfail(strict=True, raises=ReplayMismatch,
                   reason="CENSUS-D02-19: offline sync treats a changed local check-in token as a duplicate operation")
def test_offline_sync_changed_item_under_a_used_operation_is_a_typed_conflict():
    client, url, body, item, other = _synced()
    changed = {**body, "operations": [{**item, "checkin_token": str(other.checkin_token)}]}
    before = effects()
    refused = client.post(url, changed, format="json")
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
        unchanged(before)
    assert not EventCheckInEvent.objects.filter(registration=other).exists()
    assert EventRegistration.objects.values_list("status", flat=True).get(pk=other.pk) == "registered"
