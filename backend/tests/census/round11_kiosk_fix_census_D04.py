"""KIOSK-FIX (decision 1004): the kiosk sign-in proof covering a refused member as well as an unknown credential.

``services_adapter_kiosk.start`` runs the credential decision at the request clock and writes the access-log row (L-A7)
for EVERY attempt: an unknown credential, a member the presence guard refuses (no membership here: a plain
``MemberPresenceRequired``, which used to roll the attempt and its log row back) and a member who is let in. Each row's
``created_at`` is exactly the clock instant (whole microsecond clock, no local-day rounding).

Kept unregistered (see the note at the end). The behaviour itself is pinned by tests/devices/test_kiosk_start_logs_refusals_kioskfix.py.
"""
from uuid import uuid4

from tests.census.round11_r22a_world_census_D04 import EDGE, adapter_world, freeze


def _tag(world, member):
    from apps.devices.models import AdapterCredential
    from apps.devices.services_adapter_core import credential_digest
    value = uuid4().hex
    AdapterCredential.objects.create(makerspace=world["space"], user=member, kind="nfc", label="tag",
                                     digest=credential_digest(world["space"].pk, "nfc", value))
    return value


def kiosk_start(invoke, case, patch):
    from apps.accounts.models import User
    from apps.devices.models import AdapterAccessLog
    from tests.events.checkin_helpers import make_member
    world = adapter_world(case, caps=("status", "events", "checkout.kiosk"))
    space = world["space"]
    space.enabled_features = sorted(set(space.enabled_features or []) | {"inventory.self_checkout"})
    space.save(update_fields=["enabled_features"])
    outsider = User.objects.create_user(username=f"kfx-{uuid4().hex[:8]}", email=f"{uuid4().hex[:8]}@example.test",
                                        phone="1234567890", access_status=User.AccessStatus.ACTIVE)  # no membership here
    outsider_tag, member_tag = _tag(world, outsider), _tag(world, make_member(space))
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        for credential, reason in ((uuid4().hex, "unknown_credential"), (outsider_tag, "membership_required"), (member_tag, "ok")):
            freeze(patch, at)
            try:
                invoke(world["principal"], {"binding_id": world["binding_id"], "credential": {"type": "nfc", "value": credential}})
            except Exception:  # noqa: BLE001
                pass  # the presence refusal is raised after the access log is written
            rows = AdapterAccessLog.objects.filter(device=world["device"], created_at=at, reason=reason)
            assert rows.count() == 1, (case.name, at, reason)  # exactly one decision row with the request clock and the reason


_UNREGISTERED_PROOF = kiosk_start  # kept for when the presence-session world exists
# Not registered: its "ok" branch needs a member with an open presence session (to build). The refusal logging
# itself is pinned by tests/devices/test_kiosk_start_logs_refusals_kioskfix.py; round11_r24a_23 owns the census key.
CASES = {}
DATABASE_CASES = set()
