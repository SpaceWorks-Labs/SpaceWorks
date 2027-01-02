"""Round 22A shard 14 (decisions 627, 760, 898): device attestation challenges.

The challenge life is an ELAPSED duration (``DEVICE_ATTESTATION_CHALLENGE_TTL_SECONDS``), never a tenant day, so the proof is the exact microsecond rule on a persisted challenge of an approved native app.

* ``attestation.create_challenge``              ``expires_at`` is the clock plus the configured TTL
* ``attestation.live_approved_challenge``       a challenge is live while ``expires_at > now`` (strict)
* ``attestation.consume_attestation_challenge`` a burned challenge validates while ``expires_at > now`` (strict) and can never be consumed twice
"""
from datetime import timedelta

from django.conf import settings

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key

ARGS = dict(platform="android", app_id="org.spaceworks.app", environment="production")


def _world(patch):
    from tests.accounts.mobile_integration_helpers import registration
    registration()
    patch.setattr(settings, "DEVICE_ANDROID_ATTESTATION_VERIFY_URL", "https://verifier.example.test")
    patch.setattr(settings, "DEVICE_ANDROID_ATTESTATION_VERIFY_TOKEN", "private-token")


def _challenge(patch, end):
    from apps.accounts.attestation import create_challenge
    from apps.accounts.models_devices import DeviceAttestationChallenge
    freeze(patch, end - 2 * EDGE)
    raw = create_challenge(**ARGS)
    row = DeviceAttestationChallenge.objects.latest("pk")
    stamp(row, expires_at=end)
    return raw, row


def create(invoke, case, patch):
    from apps.accounts.models_devices import DeviceAttestationChallenge
    _world(patch)
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        invoke(**ARGS)
        row = DeviceAttestationChallenge.objects.latest("pk")
        assert row.expires_at == at + timedelta(seconds=settings.DEVICE_ATTESTATION_CHALLENGE_TTL_SECONDS), (case.name, at)  # elapsed seconds


def live(invoke, case, patch):
    _world(patch)
    end = case.bounds[1]
    raw, row = _challenge(patch, end)
    for at, alive in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        freeze(patch, at)
        assert (invoke(raw) is not None) is alive, (case.name, at)  # strict: AT expires_at the challenge is dead


def consume(invoke, case, patch):
    _world(patch)
    end = case.bounds[1]
    for at, valid in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        raw, row = _challenge(patch, end)
        freeze(patch, at)
        assert (invoke(raw) is not None) is valid, (case.name, at)
        row.refresh_from_db()
        assert row.consumed_at == at, (case.name, at)  # burned either way
        assert invoke(raw) is None, case.name  # never twice


def _case(name, run):
    operation = key("accounts.attestation", name)
    return operation, callable_case(operation, run)


CASES = dict((_case("create_challenge", create), _case("live_approved_challenge", live), _case("consume_attestation_challenge", consume)))
DATABASE_CASES = set(CASES)
