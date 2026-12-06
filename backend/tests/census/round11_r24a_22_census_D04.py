"""Round 24A shard 22 (decisions 627, 760, 898): security-medium eligibility is bound to the alert's own deadline.

``security_purpose.eligible`` admits a security envelope while its alert is live (``expires_at > now``, strict): AT the alert's expiry instant the medium message is no longer eligible. The alert and the
envelope are real rows of a real member of a New York space.
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def eligible(invoke, case, patch):
    from apps.accounts.models import SecurityAlert
    from apps.accounts.security_alerts import EVENTS
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.integrations.security_purpose import ALERT_SOURCE
    end = case.bounds[1]
    for at, live in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        world = mk_world(case)
        alert = fill(SecurityAlert, world.ctx, user=world.member, kind="new_device", expires_at=end, sent_at=case.bounds[0],
                     nonce_digest="n" * 40 + str(case.bounds[0].timestamp()) + str(world.member.pk))
        envelope = fill(NotificationEnvelope, world.ctx, makerspace=world.space, recipient=world.member, audience="member", feature="api_access", stream="account",
                        event=EVENTS["new_device"], source_kind=ALERT_SOURCE, source_id=str(alert.pk), revision=str(alert.pk))
        freeze(patch, at)
        assert invoke(envelope) is live, (case.name, at)  # strict: the alert's own instant is already expired


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((_case("integrations.security_purpose", "eligible", eligible),))
DATABASE_CASES = set(CASES)
