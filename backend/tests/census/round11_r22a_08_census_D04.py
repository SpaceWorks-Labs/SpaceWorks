"""Round 22A shard 08 (decisions 627, 760, 898): device identity / adapter command expiries, status snapshot windows and the email acceptance reconciliation.

Device and mail windows are ELAPSED durations or stored instants (the 24 h request-nonce life, an enrollment's ``expires_at``, a watch, a queued command, 5 s snapshot throttle, 300 s future skew), never a
tenant day, so each proof is the exact microsecond rule against a real enrolled device in a New York space. ``reconcile`` is the exception that DOES use a calendar: the allowance day is the budget
account's reset-timezone local date.

* ``services_requests.claim_signed_request``  the nonce row lives ``DEVICE_NONCE_TTL_SECONDS`` from the request clock and a replay is refused
* ``services_enrollment._locked``             an enrollment is open while ``expires_at > now`` (strict)
* ``services_identity.revoke_device``         ``revoked_at`` is the clock
* ``services_adapter_media._open``            a watch lives ``WATCH_SECONDS`` from the clock
* ``services_adapter_label.notify_adapter`` / ``services_shelf_pointer._queue``  an adapter command expires ``3600 s`` / ``120 s`` after the clock
* ``adapter_notifications.notify_session_ending``  the notice event is stamped with the clock
* ``services_integration_status.store_snapshot``  an observation may be at most ``MAX_FUTURE_SECONDS`` ahead of the clock and a snapshot within ``MIN_INTERVAL_SECONDS`` of the last is throttled (strict)
* ``mail_providers.reconciliation.reconcile``  provider evidence may not be observed after the clock (equal is accepted); the accepted day is the account-local date
"""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, stamp
from tests.census.round11_r22a_world_census_D04 import adapter_world, EDGE, freeze
from tests.census.scenarios_census_D04 import key

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def _k(module, name):
    return key(module, name)


def epoch(at):
    return (at - EPOCH) // timedelta(seconds=1)


def _slug():
    return "r22a-" + uuid4().hex[:10]


_adapter = adapter_world


def claim_signed(invoke, case, patch):
    from django.conf import settings
    from rest_framework.exceptions import AuthenticationFailed
    from apps.devices import protocol
    from apps.devices.models import Device, DeviceRequestNonce
    from apps.ed25519 import sign_bytes
    from tests.devices.helpers import active_device
    space, _, _, device_id, private = active_device(_slug())
    device = Device.objects.get(pk=device_id)
    end = case.bounds[1]
    for at in (end - EDGE, end):
        nonce = protocol.b64url_encode(uuid4().bytes)
        message = protocol.request_message(method="POST", raw_target="/api/v1/device/heartbeat", timestamp=epoch(at), nonce=nonce, body=b"")
        args = dict(device_id=device.pk, makerspace_id=space.pk, key_version=device.key_version, nonce=nonce, message=message, signature=sign_bytes(message, private), now=at)
        invoke(**args)
        row = DeviceRequestNonce.objects.get(device=device, claimed_at=at)
        assert row.expires_at == at + timedelta(seconds=settings.DEVICE_NONCE_TTL_SECONDS), (case.name, at)  # elapsed seconds
        with pytest.raises(AuthenticationFailed):
            invoke(**args)  # the same nonce is refused


def enrollment_locked(invoke, case, patch):
    from apps.devices.models import DeviceEnrollment
    from apps.devices.services_enrollment import EnrollmentGone
    from tests.devices.helpers import create_device, device_space, staff_client
    space = device_space(_slug())
    _, client = staff_client(space, _slug())
    created = create_device(client, space)["enrollment"]
    end = case.bounds[1]
    stamp(DeviceEnrollment.objects.get(pk=created["enrollment_id"]), expires_at=end)
    for at, open_ in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        freeze(patch, at)
        if open_:
            assert str(invoke(created["enrollment_id"], created["token"])[2].pk) == str(created["enrollment_id"]), (case.name, at)
        else:
            with pytest.raises(EnrollmentGone):
                invoke(created["enrollment_id"], created["token"])  # strict: AT expires_at the grant is gone


def revoke_device(invoke, case, patch):
    from tests.devices.helpers import active_device
    space, manager, _, device_id, _ = active_device(_slug())
    end = case.bounds[1]
    freeze(patch, end)
    assert invoke(manager, device_id).revoked_at == end, case.name


def watch_open(invoke, case, patch):
    from apps.devices.models import AdapterBinding
    from apps.devices.services_adapter_watch import WATCH_SECONDS
    world = _adapter(caps=("status", "media.stream"))
    binding = AdapterBinding.objects.get(pk=world["binding_id"])
    end = case.bounds[1]
    first = end - timedelta(seconds=WATCH_SECONDS)
    for at, expires in ((first, end), (end - EDGE, end), (end, end + timedelta(seconds=WATCH_SECONDS))):
        freeze(patch, at)
        watch = invoke(world["manager"], binding, "census", record=False)
        assert watch.expires_at == expires, (case.name, at)


def label_command(invoke, case, patch):
    from apps.devices.services_adapter_label import TTL_SECONDS
    world = _adapter(caps=("status", "label.print"))
    label = NS(pk=uuid4(), batch_id_snapshot=1, item_count_snapshot=1)
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        assert invoke(world["manager"], label, world["device"]).expires_at == at + timedelta(seconds=TTL_SECONDS), (case.name, at)


def pointer_command(invoke, case, patch):
    from apps.devices.models import AdapterBinding
    from apps.devices.services_shelf_pointer import COMMAND_TTL_SECONDS
    world = _adapter()
    binding = AdapterBinding.objects.get(pk=world["binding_id"])
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        row = invoke(world["space"], binding, {}, world["manager"], "devices.adapter_command_queued", {})
        assert row.expires_at == at + timedelta(seconds=COMMAND_TTL_SECONDS), (case.name, at)


def session_ending(invoke, case, patch):
    from apps.devices.models import AdapterBinding, AdapterEvent
    world = _adapter()
    binding = AdapterBinding.objects.get(pk=world["binding_id"])
    at = case.bounds[1]
    freeze(patch, at)
    assert invoke(binding, NS(pk=987_000 + uuid4().int % 1000, member_id=None, machine=NS(name="m")), 3) is False, case.name
    event = AdapterEvent.objects.get(binding=binding, event_type="session.ending_soon")
    assert (event.observed_at, event.received_at) == (at, at), case.name


def store_snapshot(invoke, case, patch):
    from rest_framework.exceptions import ValidationError
    from apps.devices.principal import DevicePrincipal
    from apps.devices.services_integration_status import MAX_FUTURE_SECONDS, MIN_INTERVAL_SECONDS
    from tests.devices.sim_agent import integrated_case, snapshot
    world = integrated_case(_slug())
    principal = DevicePrincipal.from_device(world["device"])
    end = case.bounds[1]
    future = snapshot(observed_at=epoch(end) + MAX_FUTURE_SECONDS)
    with pytest.raises(ValidationError):
        invoke(principal, future, now=end - EDGE)  # observed > now + 300 s by one microsecond
    assert invoke(principal, future, now=end) == "stored", case.name
    nxt = snapshot(observed_at=future["observed_at"] + 1)
    gap = timedelta(seconds=MIN_INTERVAL_SECONDS)
    assert invoke(principal, nxt, now=end + gap - EDGE) == "throttled", case.name
    assert invoke(principal, nxt, now=end + gap) == "stored", case.name  # strict: exactly the interval later is allowed


def reconcile(invoke, case, patch):
    from apps.accounts.models import User
    from apps.operations.models import CloudEmailBudgetAccount, CloudEmailReservation
    start, end = case.bounds
    name = _slug()
    root = User.objects.create_superuser(name, email=f"{name}@example.test", password="x" * 20)
    account = CloudEmailBudgetAccount.objects.create(key=name, provider="resend", reset_timezone="America/New_York")
    now = end + timedelta(seconds=1)
    freeze(patch, now)
    for observed, day in ((end - EDGE, case.date), (end, case.date + timedelta(days=1))):
        row = fill(CloudEmailReservation, {}, account=account, attempt_key="r22a-" + uuid4().hex, provider="resend", day=case.date, month=case.date.replace(day=1),
                   recipients=1, state="reserved")
        stamp(row, created_at=start - timedelta(days=1))
        evidence = {"version": 1, "reservation_id": row.pk, "outcome": "accepted", "source": "provider_receipt", "reference": "r22a-ref", "attempt_key": row.attempt_key,
                    "observed_at": observed.isoformat(), "provider_message_id": "msg-" + uuid4().hex[:8]}
        assert invoke(reservation_id=row.pk, actor=root, evidence=evidence) == "accepted", (case.name, observed)
        assert CloudEmailReservation.objects.get(pk=row.pk).accepted_day == day, (case.name, observed)  # the account-local date
    row = fill(CloudEmailReservation, {}, account=account, attempt_key="r22a-" + uuid4().hex, provider="resend", day=case.date, month=case.date.replace(day=1), recipients=1, state="reserved")
    stamp(row, created_at=start - timedelta(days=1))
    late = {"version": 1, "reservation_id": row.pk, "outcome": "confirmed_not_accepted", "source": "provider_support", "reference": "r22a-ref", "attempt_key": row.attempt_key,
            "observed_at": (now + EDGE).isoformat()}
    with pytest.raises(ValueError, match="email_reconciliation_observation_invalid"):
        invoke(reservation_id=row.pk, actor=root, evidence=late)  # evidence from the future is refused


def _case(module, name, run):
    return _k(module, name), callable_case(_k(module, name), run)


CASES = dict((
    _case("devices.services_requests", "claim_signed_request", claim_signed),
    _case("devices.services_enrollment", "_locked", enrollment_locked),
    _case("devices.services_identity", "revoke_device", revoke_device),
    _case("devices.services_adapter_media", "_open", watch_open),
    _case("devices.services_adapter_label", "notify_adapter", label_command),
    _case("devices.services_shelf_pointer", "_queue", pointer_command),
    _case("devices.adapter_notifications", "notify_session_ending", session_ending),
    _case("devices.services_integration_status", "store_snapshot", store_snapshot),
    _case("integrations.mail_providers.reconciliation", "reconcile", reconcile),
))
DATABASE_CASES = set(CASES)
