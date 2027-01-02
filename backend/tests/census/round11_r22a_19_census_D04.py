"""Round 22A shard 19 (decisions 627, 760, 898): chat proof consumption, proof start throttling and fan-out job leases.

Every window is an ELAPSED duration (a 10 minute proof, 60 s / 1 h start throttle, a 15 minute job lease), never a tenant day, so the proof is the exact microsecond rule on persisted rows in a New York space.

* ``notification_proofs.consume``   a proof is accepted while ``created_at <= now < expires_at`` (strict upper bound); the used challenge is consumed
* ``notification_proofs.start``     a challenge lives ``10 min`` (elapsed) and a new one is throttled while another was created within ``60 s`` (inclusive) or five within ``1 h``
* ``fanout_jobs.run``               a started job keeps its lease while ``now - started_at < STALE_START`` (strict): exactly 15 minutes later another worker takes it over
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r22a_07_census_D04 import _challenge, _config
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key

TEN, MINUTE, HOUR = timedelta(minutes=10), timedelta(seconds=60), timedelta(hours=1)


def consume(invoke, case, patch):
    from rest_framework.exceptions import ValidationError
    from apps.integrations.models_endpoints import NotificationEndpointChallenge
    from apps.integrations.notification_proofs import digest
    end = case.bounds[1]
    for at, accepted in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        world = mk_world(case)
        config = _config(world, "slack", enabled=True, personal_enabled=True, integration_identity="r22a-slack")
        code = "r22a-" + uuid4().hex
        challenge = _challenge(world, config, end - TEN)
        stamp(challenge, code_digest=digest(code), expires_at=end)
        proof = NS(code=code, integration_identity="r22a-slack", private=True, subject="U1", destination="D1")
        freeze(patch, at)
        if accepted:
            assert invoke(config, proof).user_id == world.member.pk, (case.name, at)
            assert NotificationEndpointChallenge.objects.get(pk=challenge.pk).consumed_at == at, (case.name, at)
        else:
            with pytest.raises(ValidationError):
                invoke(config, proof)  # strict: AT expires_at the proof is dead


def start(invoke, case, patch):
    from rest_framework.exceptions import Throttled
    end = case.bounds[1]
    credentials = {"account_sid": "AC" + "1" * 32, "auth_token": "2" * 32, "whatsapp_sender": "+14155550100", "public_base_url": "https://api.example.test"}

    def world_config():
        world = mk_world(case)
        config = _config(world, "whatsapp", provider="twilio", enabled=True, personal_enabled=True, integration_identity="r22a-wa", use_platform_sender=False)
        config.set_credentials(credentials)
        config.save(update_fields=["credentials"])
        return world, config
    world, config = world_config()
    freeze(patch, end)
    challenge, _ = invoke(world.member, config, "v1")
    assert challenge.expires_at == end + TEN, case.name  # an elapsed 10 minutes, never a local day
    for gap, count in ((MINUTE, 1), (HOUR, 5)):  # one within 60 s / five within 1 h throttle; strictly older ones do not
        for at, throttled in zip((end - EDGE, end, end + EDGE), (True, True, False), strict=True):
            world, config = world_config()
            for _ in range(count):
                _challenge(world, config, end - gap)
            freeze(patch, at)
            if throttled:
                with pytest.raises(Throttled):
                    invoke(world.member, config, "v1")
            else:
                assert invoke(world.member, config, "v1")[0].expires_at == at + TEN, (case.name, gap, at)


def fanout_run(invoke, case, patch):
    from apps.integrations.fanout_jobs import STALE_START
    from apps.integrations.models_contract import NotificationEnvelope
    end = case.bounds[1]
    for at, leased in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        world = mk_world(case)
        started = end - STALE_START
        job = {"fn": "apps.integrations.fanout_jobs.census_missing", "args": [], "kwargs": {}, "state": "started", "attempts": 1, "started_at": started.isoformat()}
        envelope = fill(NotificationEnvelope, world.ctx, makerspace=world.space, recipient=world.member, feature="census", event="e", audience="staff", source_kind="legacy.lifecycle",
                        dedup_key="r22a-" + uuid4().hex, processed_at=None, context={"fanout": job})
        freeze(patch, at)
        assert invoke(envelope) is False, (case.name, at)
        state = NotificationEnvelope.objects.get(pk=envelope.pk).context["fanout"]["state"]
        assert state == ("started" if leased else "dead"), (case.name, at)  # strict: exactly 15 minutes later the job is taken over (unknown fn -> dead)


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("integrations.notification_proofs", "consume", consume),
    _case("integrations.notification_proofs", "start", start),
    _case("integrations.fanout_jobs", "run", fanout_run),
))
DATABASE_CASES = set(CASES)
