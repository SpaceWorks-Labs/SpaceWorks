"""Round 15 lane A shard 04 (decisions 760, 898): the adapter webhook-push world - one device, one enabled endpoint, one pending delivery.

The public-URL check and the adapters switch are configuration, not time, so both are fixed to "allowed"; the HTTP POST is an injected recorder. The clock is the ``now`` handed in (or the frozen clock):

* ``services_adapter_webhook._claim`` / ``deliver``  a pending push is claimed / delivered once ``next_attempt_at <= now`` (inclusive); the Celery task is a thin wrapper credited through ``deliver``
* ``services_adapter_webhook._fail``  the retry is scheduled an ELAPSED backoff later (30 s after the first failure, 3600 s once the table is exhausted, decision 898) and the endpoint is
  disabled AT ``now`` on the tenth consecutive failure
* ``services_adapter_webhook.wake``  the pushed envelope's ``created_at`` is the epoch second of the instant the event happened
"""
from datetime import timedelta
from unittest import mock
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, liveness, make, tenants
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import EDGE, key

_URL = "https://hooks.example.test/push"
_W = "apps.devices.services_adapter_webhook"


def _device(tenant, value):
    return make("apps.devices.models_identity.Device", "last_seen_at", status="active", offline_since=None,
                public_key=lambda t, v: uuid4().hex, key_fingerprint=lambda t, v: uuid4().hex)(tenant, value)


def _hook(tenant, device, **values):
    from apps.devices.models import AdapterWebhook
    return fill(AdapterWebhook, tenant.ctx, makerspace=tenant.space, device=device, url=_URL, enabled=True, **values)


def _pending(tenant, value, *, attempts=0):
    device = _device(tenant, value)
    hook = _hook(tenant, device)
    row = make("apps.devices.models_adapter_push.AdapterWebhookDelivery", "next_attempt_at", status="pending", attempts=attempts,
               device=lambda t, v: device, event_type="census", envelope={"type": "census"})(tenant, value)
    row.hook = hook
    return row


def _due(tenant, value):
    return _pending(tenant, value)


def _gates():
    return (mock.patch(_W + "._clean_url", side_effect=lambda url: url), mock.patch(_W + ".adapters_enabled", return_value=True))


def _claimed(invoke, tenant, at, row):
    clean, enabled = _gates()
    with clean, enabled:
        got = invoke(row.pk, at)
    return set() if isinstance(got, str) else {row.pk}


def _delivered(invoke, tenant, at, row):
    clean, enabled = _gates()
    with clean, enabled:
        got = invoke(str(row.pk), now=at, post=lambda url, body, headers: 200)
    return {row.pk} if got == "delivered" else set()


def fail(invoke, case, patch):
    from apps.devices.models import AdapterWebhook, AdapterWebhookDelivery
    end = case.bounds[1]
    own, _foreign = tenants(mk_world(case))
    for at in (end - EDGE, end, end + EDGE):
        for attempts, failures, seconds, dead, disabled in ((0, 0, 30, False, False), (5, 9, 3600, True, True)):
            row = _pending(own, end, attempts=attempts)
            hook = row.hook
            AdapterWebhook.objects.filter(pk=hook.pk).update(consecutive_failures=failures)
            hook.refresh_from_db()
            invoke(row, hook, at, code="delivery_failed")
            fresh, fresh_hook = AdapterWebhookDelivery.objects.get(pk=row.pk), AdapterWebhook.objects.get(pk=hook.pk)
            assert fresh.next_attempt_at == at + timedelta(seconds=seconds), (case.name, at, attempts)
            assert (fresh.status == AdapterWebhookDelivery.Status.DEAD) is dead, (case.name, at, attempts)
            assert (fresh_hook.disabled_at == at) is disabled and fresh_hook.enabled is not disabled, (case.name, at, attempts)


def wake(invoke, case, patch):
    end = case.bounds[1]
    own, _foreign = tenants(mk_world(case))
    device = _device(own, end)
    _hook(own, device)
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        with mock.patch("apps.devices.tasks.deliver_adapter_webhook_task"):
            row = invoke(device, "census.event")
        assert row is not None and row.envelope["created_at"] == int(at.timestamp()), (case.name, at)


CASES = {
    key("devices.services_adapter_webhook", "_claim"): liveness(key("devices.services_adapter_webhook", "_claim"), ((_due, "due_lte", ZERO),),
                                                               _claimed, scoped=False, per_probe=True),
    key("devices.services_adapter_webhook", "deliver"): liveness(key("devices.services_adapter_webhook", "deliver"), ((_due, "due_lte", ZERO),),
                                                                _delivered, scoped=False, per_probe=True),
    key("devices.services_adapter_webhook", "_fail"): callable_case(key("devices.services_adapter_webhook", "_fail"), fail),
    key("devices.services_adapter_webhook", "wake"): callable_case(key("devices.services_adapter_webhook", "wake"), wake),
}
DATABASE_CASES = set(CASES)
