"""Decision 2330: the offline roster of staff limited to one unit holds no plain check-in code of other units' guests."""
import json
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.events import badge_credentials, badge_desk, badge_prints, checkin_roster, unit_scope
from apps.events.checkin_fingerprint import fingerprint, new_salt
from apps.events.models import Event
from apps.events.serializers_checkin_offline import OfflineRosterRegistrationSerializer
from tests.events.checkin_helpers import client_for
from tests.events.test_unit_scope_1 import World

NEAR, FAR = "0b5b3c9e-6f0e-4a57-9d5c-0a1b2c3d4e5f", "7f1d2c3b-4a59-4687-9a0b-c1d2e3f4a5b6"


class Rows(list):
    """Stands in for the registration queryset."""
    filter = select_related = order_by = lambda self, *a, **k: self


@pytest.fixture
def event(monkeypatch):
    rows = Rows(SimpleNamespace(pk=pk, member_id=who, name=name, checkin_token=code)
                for pk, who, name, code in ((1, 20, "Near", NEAR), (2, 30, "Far", FAR), (3, None, "Guest", FAR[::-1])))
    monkeypatch.setattr(checkin_roster, "EventRegistration",
                        SimpleNamespace(objects=rows, Status=SimpleNamespace(REGISTERED="registered")))
    monkeypatch.setattr(checkin_roster, "host_waiver_state", lambda row: "not_required")
    monkeypatch.setattr(badge_credentials, "current_checkin_payload", lambda row: row.checkin_token)
    monkeypatch.setattr(badge_desk, "rows", lambda event, found, **_: [{"registration_id": row.pk} for row in found])
    monkeypatch.setattr(unit_scope, "allowed_ids", lambda actor, space: {20} if actor.limited else None)
    return SimpleNamespace(pk=4, makerspace_id=9, makerspace=SimpleNamespace(pk=9))


@pytest.fixture(params=[True, False], ids=["desk-print", "plain"])
def desk_print(request, monkeypatch):
    monkeypatch.setattr(badge_prints, "desk_print_on", lambda space: request.param)


def test_the_fingerprint_is_the_one_the_device_computes():
    # The same value is in frontend/src/features/staff/offlineScanMatch.test.ts.
    assert fingerprint("salt", f" {FAR.upper()} ") == (
        "0377d26bfaae37493705b6fc9945347ea057e1d5e5844213d62b26897d670940")
    assert new_salt() != new_salt()


def test_only_uuid_codes_are_compared_in_any_case():
    """unit-scope-wider-1-r3 F3: the sync reads a SWEC2 code exactly, so the device must not accept another case."""
    assert fingerprint("salt", " SWEC2.AbCdEf ") == (
        "7f3aa8d0c5cea317d9fca585cb8cfa84aa4fe57866e0cb64d7d4034a7b3d43c1")
    assert len({fingerprint("salt", code) for code in ("SWEC2.AbCdEf", "SWEC2.ABCDEF", "swec2.AbCdEf")}) == 3


def test_a_limited_roster_holds_no_code_of_another_unit(event, desk_print):
    near, far, guest = checkin_roster.minimum_roster(event, SimpleNamespace(limited=True), salt="salt")
    assert near["checkin_token"] == NEAR and "checkin_fingerprint" not in near
    assert far["checkin_token"] == "" and far["checkin_fingerprint"] == fingerprint("salt", FAR)
    sent = [OfflineRosterRegistrationSerializer(row).data for row in (far, guest)]
    assert FAR not in json.dumps(sent) and FAR[::-1] not in json.dumps(sent)
    assert not any(row.get("checkin_payload") or row.get("badge") or row["name"] for row in sent)


def test_the_door_and_whole_space_staff_keep_every_code(event, desk_print):
    for actor in (None, SimpleNamespace(limited=False)):
        rows = checkin_roster.minimum_roster(event, actor, salt="salt")
        assert [row["checkin_token"] for row in rows] == [NEAR, FAR, FAR[::-1]]
        assert not any("checkin_fingerprint" in row for row in rows)


@pytest.mark.django_db
def test_a_scan_of_another_units_guest_still_syncs():
    world = World("wider-1b")
    now = timezone.now()
    Event.objects.filter(pk=world.event.pk).update(starts_at=now, ends_at=now + timedelta(hours=2))  # the door is open
    client, far = client_for(world.lead), world.rows["far"]
    roster = client.get(reverse("admin-event-check-in-offline-roster", kwargs={"pk": world.event.pk}))
    assert roster.status_code == 200, roster.data
    assert str(far.checkin_token) not in roster.content.decode()
    row = next(row for row in roster.data["registrations"] if row["registration_id"] == far.pk)
    assert row["checkin_fingerprint"] == fingerprint(roster.data["code_salt"], str(far.checkin_token))
    sent = client.post(reverse("admin-event-check-in-offline-sync", kwargs={"pk": world.event.pk}), {
        "lease_token": roster.data["lease_token"], "operations": [{
            "operation_id": str(uuid4()), "checkin_token": str(far.checkin_token),
            "reported_occurred_at": timezone.now().isoformat()}]}, format="json")
    assert sent.status_code == 200 and sent.data["results"][0]["outcome"] == "applied", sent.data
