"""L-A7 for the kiosk: every sign-in attempt writes its access-log row, including a refused member (decision 1004).

The presence guard's refusals (`MemberPresenceRequired`, `WaiverAcceptanceRequired`, `PresenceRequired`) are plain
Exceptions, not DRF ones; they used to escape `_admit` and roll the whole attempt (and its log row) back.
"""
from uuid import uuid4

import pytest

from apps.devices import services_adapter_kiosk as kiosk
from apps.devices.models import AdapterAccessLog, AdapterCredential
from apps.devices.services_adapter_core import credential_digest
from apps.presence.guard import MemberPresenceRequired
from tests.census.round11_r22a_world_census_D04 import adapter_world
from tests.events.checkin_helpers import make_member

pytestmark = pytest.mark.django_db


def _world():
    world = adapter_world(caps=("status", "events", "checkout.kiosk"))
    space = world["space"]
    space.enabled_features = sorted(set(space.enabled_features or []) | {"inventory.self_checkout"})
    space.save(update_fields=["enabled_features"])
    return world


def _body(world, value):
    return {"binding_id": world["binding_id"], "credential": {"type": "nfc", "value": value}}


def _tag(world, member):
    value = uuid4().hex
    AdapterCredential.objects.create(makerspace=world["space"], user=member, kind="nfc", label="tag",
                                     digest=credential_digest(world["space"].pk, "nfc", value))
    return value


def _rows(world):
    return AdapterAccessLog.objects.filter(device=world["device"])


def test_member_who_is_not_present_is_refused_and_logged_once():
    from apps.accounts.models import User
    world = _world()
    outsider = User.objects.create_user(username=f"out-{uuid4().hex[:8]}", email=f"{uuid4().hex[:8]}@example.test",
                                        phone="1234567890", access_status=User.AccessStatus.ACTIVE)  # no membership here
    value = _tag(world, outsider)
    with pytest.raises(MemberPresenceRequired):
        kiosk.start(world["principal"], _body(world, value))
    row = _rows(world).get()
    assert (row.allowed, row.reason, row.member_id) == (False, "membership_required", outsider.pk)
    assert row.credential_type == "nfc"


def _present(world, member):
    from datetime import timedelta

    from django.utils import timezone

    from apps.presence.models import PresenceSession
    now = timezone.now()
    PresenceSession.objects.create(makerspace=world["space"], member=member, started_at=now, expires_at=now + timedelta(hours=1))


def test_member_without_a_checkin_session_is_refused_and_logged_once():
    from apps.presence.guard import PresenceRequired
    world = _world()
    member = make_member(world["space"])
    with pytest.raises(PresenceRequired):
        kiosk.start(world["principal"], _body(world, _tag(world, member)))
    row = _rows(world).get()
    assert (row.allowed, row.reason, row.member_id) == (False, "presence_required", member.pk)


def test_present_member_still_starts_a_session_and_logs_ok():
    world = _world()
    member = make_member(world["space"])
    _present(world, member)
    result = kiosk.start(world["principal"], _body(world, _tag(world, member)))
    assert result["allowed"] is True and result["session_id"]
    row = _rows(world).get()
    assert (row.allowed, row.reason, row.member_id) == (True, "ok", member.pk)


def test_unknown_credential_is_still_denied_and_logged():
    world = _world()
    result = kiosk.start(world["principal"], _body(world, uuid4().hex))
    assert result["allowed"] is False and result["decision"] == "denied"
    row = _rows(world).get()
    assert (row.allowed, row.reason, row.member_id) == (False, "unknown_credential", None)
