"""Round 15 lane A shard 05 (decisions 760, 898): the adapter command queue - one active adapter device, one enabled binding, one command.

A command is alive STRICTLY before its instants (``expires_at > now`` / ``lease_expires_at > now``); at the instant it is expired / lapsed. The adapters switch and the per-capability child switch are
configuration, not time, so both are fixed to "on"; the principal is the signed-device identity the API layer would hand in.

* ``services_adapter_commands.lease``  a queued command is handed to the adapter only while ``expires_at > now``; at the instant it expires instead
* ``services_adapter_commands.acknowledge``  an ack holding the right token completes a LEASED command only while ``lease_expires_at > now`` (a lapsed lease is refused with 410) and
  ``expires_at > now`` (an expired command is refused with 410)
* ``services_adapter_offline.flag_for``  an offline ALLOW is flagged only STRICTLY outside the 300 s skew: a credential created more than 300 s after the decision, one disabled more than 300 s
  before it, or a cache that expired more than 300 s before it (elapsed seconds, never a calendar day)
"""
import hashlib
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest import mock

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
_TOKEN = "census-lease-token-" + "x" * 24
_M = "apps.devices.services_adapter_commands"
_A = "apps.devices.adapter_access"


def _command(tenant, value, *, field, status, **values):
    from apps.devices.models import AdapterBinding
    from uuid import uuid4
    device = make("apps.devices.models_identity.Device", "last_seen_at", kind="adapter", status="active", offline_since=None, key_version=1,
                  public_key=lambda t, v: uuid4().hex, key_fingerprint=lambda t, v: uuid4().hex)(tenant, value)
    binding = fill(AdapterBinding, tenant.ctx, makerspace=tenant.space, device=device, target_type="space", capabilities=["control"], enabled=True)
    row = make("apps.devices.models_adapter.AdapterCommand", field, status=status, device=lambda t, v: device, binding=lambda t, v: binding,
               device_key_version=1, capability="control", command="on", **values)(tenant, value)
    row.principal = NS(makerspace_id=tenant.space.pk, device_id=device.pk, key_version=1)
    return row


def _queued(tenant, value):
    return _command(tenant, value, field="expires_at", status="queued")


def _leased_lapse(tenant, value):
    digest = hashlib.sha256(_TOKEN.encode("utf-8")).hexdigest()
    return _command(tenant, value, field="lease_expires_at", status="leased", lease_token_digest=digest, expires_at=lambda t, v: v + DAY)


def _leased_ttl(tenant, value):
    digest = hashlib.sha256(_TOKEN.encode("utf-8")).hexdigest()
    return _command(tenant, value, field="expires_at", status="leased", lease_token_digest=digest, lease_expires_at=lambda t, v: v + DAY)


def _gates():
    return (mock.patch(_A + ".adapters_enabled", return_value=True), mock.patch(_M + ".adapters_enabled", return_value=True),
            mock.patch(_M + ".switch_for", return_value=None))


def _leased(invoke, tenant, at, row):
    first, second, third = _gates()
    with first, second, third:
        got = invoke(row.principal)["command"]
    return {row.pk} if got is not None and got["command_id"] == str(row.pk) else set()


def _acked(invoke, tenant, at, row):
    from apps.devices.services_adapter_core import AdapterError
    first, second, third = _gates()
    with first, second, third:
        try:
            got = invoke(row.principal, row.pk, {"lease_token": _TOKEN, "outcome": "succeeded"})
        except AdapterError:
            return set()
    return {row.pk} if got["status"] == "succeeded" else set()


def flag_for(invoke, case, patch):
    from uuid import uuid4

    from apps.devices.models import AdapterAccessCache, AdapterBinding
    from tests.census.round11_mk_world_census_D04 import mk_world
    from tests.census.round11_r5_world_census_D04 import tenants
    decided = case.bounds[1]
    own = tenants(mk_world(case))[0]
    device = make("apps.devices.models_identity.Device", "last_seen_at", kind="adapter", status="active", offline_since=None, key_version=1,
                  public_key=lambda t, v: uuid4().hex, key_fingerprint=lambda t, v: uuid4().hex)(own, decided)
    binding = fill(AdapterBinding, own.ctx, makerspace=own.space, device=device, target_type="space", capabilities=["control"], enabled=True)
    skew, edge = timedelta(seconds=300), timedelta(microseconds=1)
    assert invoke(binding, NS(created_at=decided, disabled_at=None), decided, False) is None  # a denial opened nothing
    assert invoke(binding, None, decided, True) == "digest_not_in_cache"
    assert invoke(binding, NS(created_at=decided, disabled_at=None), decided, True) == "no_cache_issued"
    cache = fill(AdapterAccessCache, own.ctx, binding=binding, makerspace=own.space, issued_at=decided - 2 * skew, expires_at=decided + 1000 * skew)
    for created, expected in ((decided + skew, None), (decided + skew + edge, "digest_not_in_cache")):
        assert invoke(binding, NS(created_at=created, disabled_at=None), decided, True) == expected, (case.name, created)
    for disabled, expected in ((decided - skew, None), (decided - skew - edge, "digest_not_in_cache")):
        assert invoke(binding, NS(created_at=decided, disabled_at=disabled), decided, True) == expected, (case.name, disabled)
    for expires, expected in ((decided - skew, None), (decided - skew - edge, "cache_expired")):
        AdapterAccessCache.objects.filter(pk=cache.pk).update(expires_at=expires)
        assert invoke(binding, NS(created_at=decided, disabled_at=None), decided, True) == expected, (case.name, expires)


_K = "devices.services_adapter_commands"
CASES = {
    key(_K, "lease"): liveness(key(_K, "lease"), ((_queued, "live_gt", ZERO),), _leased, scoped=False, per_probe=True),
    key(_K, "acknowledge"): liveness(key(_K, "acknowledge"), ((_leased_lapse, "live_gt", ZERO), (_leased_ttl, "live_gt", ZERO)), _acked,
                                     scoped=False, per_probe=True),
    key("devices.services_adapter_offline", "flag_for"): callable_case(key("devices.services_adapter_offline", "flag_for"), flag_for),
}
DATABASE_CASES = set(CASES)
