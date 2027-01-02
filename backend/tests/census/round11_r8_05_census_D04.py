"""Round 11 round-8 shard 05 (decision 832): push-delivery lease claims from ONE table.

Two lease protocols on two row families, each judged on the stored ``lease_until`` against ``now``
(``liveness`` clock ``end - 1us`` / ``end`` / ``end + 1us`` of the New York scenario day; all are fresh-row sweeps):

* ``member_push_leases`` over ``PushDeliveryAttempt``: a ``sending`` row is reclaimable once its lease has ended STRICTLY
  (``lease_until < now``, ``due_lt``); ``pending`` / ``failed`` rows are always reclaimable. ``due_deliveries`` (the filter), ``claim`` (re-leases: ``attempts`` 1 -> 2) and ``skip`` (-> ``skipped``) share it.
* ``envelope_push_leases`` over ``MemberPushDelivery``: a ``sending`` row whose lease ended AT the instant
  (``lease_until <= now``, ``due_lte``) is parked as ``held`` (the provider outcome is unknown) by ``hold_expired``
  and by the first step of ``claim``; a ``pending`` row is never held.
"""
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r7_02_census_D04 import _envelope
from tests.census.round11_r8_world_census_D04 import ZERO, effect, liveness
from tests.census.scenarios_census_D04 import key


def _device(tenant):
    from django.utils import timezone

    from apps.accounts.models_devices import DeviceGrant, NativeAppRegistration
    from apps.integrations.models import PushDevice
    now = timezone.now()
    registration = NativeAppRegistration.objects.filter(
        platform="apple", environment="development", status=NativeAppRegistration.Status.APPROVED).first()
    registration = registration or NativeAppRegistration.objects.create(
        app_id="r8.census", platform="apple", environment="development", verifier_config_key="test",
        status=NativeAppRegistration.Status.APPROVED)
    app = registration.app_id
    grant = DeviceGrant.objects.create(
        registration=registration, user=tenant.member, platform="apple", app_id=app, signing_identity="test",
        environment="development", attestation_subject_fingerprint=uuid4().hex + uuid4().hex, attested_at=now,
        last_used_at=now)
    return PushDevice.objects.create(
        user=tenant.member, makerspace=tenant.space, device_grant=grant, provider="apns", environment="development",
        token_ciphertext="secret", token_fingerprint=uuid4().hex + uuid4().hex)


def _attempt(tenant, value, **extra):
    from apps.integrations.models import NotificationDeliveryLog, PushDeliveryAttempt
    log = fill(NotificationDeliveryLog, tenant.ctx, makerspace=tenant.space)
    values = {"delivery_log": log, "push_device": _device(tenant), "status": "sending", "lease_until": value, "attempts": 1}
    values.update(extra)
    return fill(PushDeliveryAttempt, tenant.ctx, **values)


def _attempt_pending(tenant, value):
    return _attempt(tenant, value, status="pending", attempts=0)


def _child(tenant, value, **extra):
    from apps.integrations.models_contract import NotificationDelivery
    from apps.notifications.models_push import MemberPushDelivery
    delivery = fill(NotificationDelivery, tenant.ctx, envelope=_envelope(tenant, value), provider="census")
    values = {"envelope_delivery": delivery, "push_device": _device(tenant), "status": "sending", "lease_until": value}
    values.update(extra)
    return fill(MemberPushDelivery, tenant.ctx, **values)


def _child_pending(tenant, value):
    return _child(tenant, value, status="pending")


def _attempts():
    from apps.integrations.models import PushDeliveryAttempt
    return PushDeliveryAttempt.objects.all()


def _children():
    from apps.notifications.models_push import MemberPushDelivery
    return MemberPushDelivery.objects.all()


def _due(invoke, tenant, at, row):
    return invoke(_attempts(), at)


def _claim_attempt(invoke, tenant, at, row):
    invoke(_attempts())


def _skip_attempt(invoke, tenant, at, row):
    invoke(_attempts(), "census")


def _hold(invoke, tenant, at, row):
    invoke(_children())


_ATTEMPT = ((_attempt, "due_lt", ZERO), (_attempt_pending, "always", ZERO))
_CHILD = ((_child, "due_lte", ZERO), (_child_pending, "never", ZERO))
_TABLE = (
    ("notifications.member_push_leases", "due_deliveries", _ATTEMPT, _due, {}),
    ("notifications.member_push_leases", "claim", _ATTEMPT[:1],
     effect(_claim_attempt, lambda row: row.attempts == 2), {"per_probe": True}),
    ("notifications.member_push_leases", "skip", _ATTEMPT[:1],
     effect(_skip_attempt, lambda row: row.status == "skipped"), {"per_probe": True}),
    ("notifications.envelope_push_leases", "hold_expired", _CHILD,
     effect(_hold, lambda row: row.status == "held"), {"per_probe": True}),
    ("notifications.envelope_push_leases", "claim", _CHILD,
     effect(lambda invoke, tenant, at, row: invoke(_children()), lambda row: row.status == "held"), {"per_probe": True}),
)

CASES = {}
for _module, _name, _checks, _call, _options in _TABLE:
    _operation = key(_module, _name)
    CASES[_operation] = liveness(_operation, _checks, _call, scoped=False, **_options)
DATABASE_CASES = set(CASES)
