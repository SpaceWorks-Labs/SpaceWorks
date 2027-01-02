"""Round 22A shard 23 (decisions 627, 760, 898): delivery acceptance stamps, destination opt-outs and Meta transient retry.

* ``notification_email_source._finish_locked``  a sent mail stamps the leg's ``accepted_at`` with the mail's own ``sent_at`` (the clock only when it has none)
* ``notification_destination_events.apply_destination_event``  an opt-out revokes endpoints whose newest proof is at or before the decision instant (inclusive); the decision instant defaults to the clock
* ``notification_wa_callback_apply._apply_fact``  a transient failure re-arms the leg ``min(30 * 2 ** attempts, 3600)`` ELAPSED seconds after the clock
  (the work of the removed ``notification_wa_meta_ingress._retry_failure``; re-pointed in line-messages-02-r2, same assertion)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r22a_06_census_D04 import _leg
from tests.census.round11_r22a_07_census_D04 import _config
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def finish_locked(invoke, case, patch):
    from apps.audit import services as audit
    from apps.integrations.models_contract import NotificationDelivery
    from apps.integrations.models_email import EmailLog
    start, end = case.bounds
    freeze(patch, end)
    for sent_at, expected in ((start, start), (None, end)):
        world = mk_world(case)
        leg = _leg(world, channel="email", provider="builtin", state="retrying", retryable=True)
        log = fill(EmailLog, world.ctx, makerspace=world.space, recipient=world.member, to_email="r22a@example.test", subject="s", source_kind="notification.envelope",
                   source_id=leg.envelope_id, source_metadata={"delivery_id": leg.pk}, sent_at=sent_at)
        invoke(log, audit, lambda: None)
        leg = NotificationDelivery.objects.get(pk=leg.pk)
        assert (leg.state, leg.accepted_at, leg.sent_at) == ("sent", expected, expected), (case.name, sent_at)


def destination_event(invoke, case, patch):
    from apps.integrations.models_endpoints import NotificationEndpoint
    end = case.bounds[1]
    event = NS(opt_out=True, opt_in=False, inbound=False, identity_digest="r22a-id", endpoint_id=None)
    for mode in ("decision", "clock"):
        for at, revoked in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
            world = mk_world(case)
            config = _config(world, "slack", enabled=True, personal_enabled=True, integration_identity="r22a-slack")
            endpoint = fill(NotificationEndpoint, world.ctx, makerspace=world.space, user=world.member, channel="slack", provider="slack", destination="D1", provider_subject="U1",
                            identity_digest="r22a-id", configuration=config, integration_identity=config.integration_identity, integration_generation=config.generation,
                            verified_at=end, consented_at=end - timedelta(hours=1), consent_version="v1")
            if mode == "decision":
                invoke(config, event, identity_digest="r22a-id", decision_at=at)
            else:
                freeze(patch, at)
                invoke(config, event, identity_digest="r22a-id")
            endpoint.refresh_from_db()
            assert (endpoint.revoked_at is not None) is revoked, (case.name, mode, at)  # inclusive: a proof AT the decision instant is revoked


def retry_failure(invoke, case, patch):
    from apps.integrations.models_contract import NotificationDelivery
    end = case.bounds[1]
    freeze(patch, end)
    for attempts in (1, 2, 3):  # below MAX_ATTEMPTS (4); at the budget the leg fails instead of retrying
        world = mk_world(case)
        config = _config(world, "whatsapp", provider="meta", enabled=True, personal_enabled=True, integration_identity="r22a-meta")
        leg = _leg(world, state="accepted", attempt_count=attempts, integration_generation=config.generation, integration_identity=config.integration_identity, provider_id="")
        event = NS(state="failed", provider_id="wamid." + uuid4().hex[:8])  # Meta code 131000: transient
        # (row, envelope, event, attempt, historical, phone, observation, moment, fallback); not terminal
        assert invoke(leg, leg.envelope, event, attempts, False, "", {"error_code": "131000"}, None, None) is False, (case.name, attempts)
        got = NotificationDelivery.objects.get(pk=leg.pk)
        assert got.next_attempt_at == end + timedelta(seconds=min(30 * 2 ** attempts, 3600)), (case.name, attempts)  # elapsed seconds, capped at an hour
        assert (got.state, got.retryable, got.claim_until) == ("retrying", True, None), case.name


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("integrations.notification_email_source", "_finish_locked", finish_locked),
    _case("integrations.notification_destination_events", "apply_destination_event", destination_event),
    _case("integrations.notification_wa_callback_apply", "_apply_fact", retry_failure),
))
DATABASE_CASES = set(CASES)
