"""Round 22A shard 07 (decisions 627, 760, 898): chat-install challenges and the per-channel daily quota.

* ``notification_slack_oauth.install_challenge``  a challenge lives ``10 min`` (elapsed) and a new one is throttled while another was created within ``60 s`` (inclusive) or five within ``1 h``
* ``notification_slack_oauth.read_state``         an OAuth state is usable while the challenge ``expires_at > now`` (strict)
* ``notification_quotas.reserve``                 the daily counter is the SPACE-LOCAL calendar day: a full day (``usage.day`` == local date) refuses until local midnight, then restarts at 1
"""
from datetime import timedelta
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key

TEN, MINUTE, HOUR = timedelta(minutes=10), timedelta(seconds=60), timedelta(hours=1)


def _k(module, name):
    return key(module, name)


def _config(world, channel="slack", **extra):
    from apps.integrations.models_endpoints import ChannelConfiguration
    return fill(ChannelConfiguration, world.ctx, makerspace=world.space, channel=channel, provider=extra.pop("provider", channel), **extra)


def _challenge(world, config, created, **extra):
    from apps.integrations.models_endpoints import NotificationEndpointChallenge
    row = fill(NotificationEndpointChallenge, world.ctx, makerspace=world.space, user=world.member, configuration=config, integration_generation=config.generation,
               integration_identity=config.integration_identity, code_digest="r22a" + uuid4().hex + uuid4().hex[:28], expires_at=created + TEN, consented_at=created,
               consent_version="slack-install", **extra)
    return stamp(row, created_at=created)


def install_challenge(invoke, case, patch):
    from rest_framework.exceptions import Throttled
    end = case.bounds[1]
    freeze(patch, end)
    world = mk_world(case)
    challenge, _ = invoke(world.member, _config(world))
    assert challenge.expires_at == end + TEN, case.name  # an elapsed 10 minutes, never a local day
    for gap, count in ((MINUTE, 1), (HOUR, 5)):  # one within 60 s / five within 1 h throttle; strictly older ones do not
        for at, throttled in zip((end - EDGE, end, end + EDGE), (True, True, False), strict=True):
            world = mk_world(case)
            config = _config(world)
            for _ in range(count):
                _challenge(world, config, end - gap)
            freeze(patch, at)
            if throttled:
                with pytest.raises(Throttled):
                    invoke(world.member, config)
            else:
                assert invoke(world.member, config)[0].expires_at == at + TEN, (case.name, gap, at)


def read_state(invoke, case, patch):
    from django.core import signing
    from rest_framework.exceptions import ValidationError
    from apps.integrations.notification_slack_oauth import SALT, install_challenge as start
    end = case.bounds[1]
    world = mk_world(case)
    config = _config(world)
    freeze(patch, end - 2 * EDGE)
    challenge, code = start(world.member, config)
    stamp(challenge, expires_at=end)
    state = signing.dumps({"challenge": challenge.pk, "purpose": "install", "code": code}, salt=SALT)
    for at, usable in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        freeze(patch, at)
        if usable:
            assert invoke(config, state, purpose="install")[0].pk == challenge.pk, (case.name, at)
        else:
            with pytest.raises(ValidationError):
                invoke(config, state, purpose="install")  # strict: AT expires_at the proof is dead


def reserve(invoke, case, patch):
    from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
    end = case.bounds[1]
    for at, allowed in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
        world = mk_world(case)
        _config(world, "email", quotas={"daily_limit": 1}, usage={"day": case.date.isoformat(), "total": 1, "recipients": {}})
        envelope = fill(NotificationEnvelope, world.ctx, makerspace=world.space, recipient=world.member, feature="census", event="e", audience="member", source_kind="census",
                        dedup_key="r22a-" + uuid4().hex)
        leg = fill(NotificationDelivery, world.ctx, makerspace=world.space, envelope=envelope, channel="email", target_key="r22a-" + uuid4().hex[:20], provider="builtin")
        freeze(patch, at)
        assert invoke(leg) is allowed, (case.name, at)  # the space-local day changes at LOCAL midnight


def _case(module, name, run):
    return _k(module, name), callable_case(_k(module, name), run)


CASES = dict((
    _case("integrations.notification_slack_oauth", "install_challenge", install_challenge),
    _case("integrations.notification_slack_oauth", "read_state", read_state),
    _case("integrations.notification_quotas", "reserve", reserve),
))
DATABASE_CASES = set(CASES)
