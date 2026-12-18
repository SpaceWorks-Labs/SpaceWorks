"""Round 24A shard 17 (decisions 627, 760, 898): notification due-time selection, proofs and consent lifting (stored instants, never calendar days).

* ``mail_providers.chunks._phase``                    the personal-notification phase selects an envelope once ``available_at <= now`` (INCLUSIVE)
* ``notification_telegram_callbacks.handle_start``    a chat-binding code is honoured while ``expires_at > now`` (strict)
* ``notification_whatsapp_consent.record_proof_consent``  a proof lifts only the suppressions with ``created_at <= received_at`` (INCLUSIVE; the proof's observed time is the clock); a newer one stays
"""
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def phase(invoke, case, patch):
    from apps.integrations import notification_tasks
    from apps.integrations.models_contract import NotificationEnvelope
    delivered = []
    patch.setattr(notification_tasks, "deliver_envelope", lambda pk: delivered.append(pk))
    end = case.bounds[1]
    context = NS(limit=5, deadline=None, check=lambda: None)
    for at, due in ((end - EDGE, False), (end, True)):
        world = mk_world(case)
        envelope = fill(NotificationEnvelope, world.ctx, makerspace=world.space, available_at=end, processed_at=None)
        delivered.clear()
        freeze(patch, at)
        result = invoke("personal", context, envelope.pk - 1)
        assert (envelope.pk in delivered) is due and result["processed"] == int(due), (case.name, at)  # due AT available_at


def handle_start(invoke, case, patch):
    from apps.integrations import dispatch_channels, notification_proofs
    from apps.integrations import notification_telegram_callbacks as module
    from apps.integrations.models import ChannelConfiguration
    from apps.integrations.models_endpoints import NotificationEndpointChallenge
    from apps.makerspaces import platform
    seen = []
    patch.setattr(module, "_technician_opt_in", lambda parsed: None)
    patch.setattr(dispatch_channels, "channel_module_blocks", lambda space, channel: False)
    patch.setattr(platform, "module_enabled", lambda space, name: True)
    patch.setattr(notification_proofs, "verified_callback", lambda config, request, **kw: seen.append(config.pk))
    end = case.bounds[1]
    for at, live in ((end - EDGE, True), (end, False)):
        world = mk_world(case)
        code = "census-" + uuid4().hex
        patch.setattr(module, "private_start", lambda request, code=code: (code,))
        config = fill(ChannelConfiguration, world.ctx, makerspace=world.space, channel="telegram", provider="telegram")
        fill(NotificationEndpointChallenge, world.ctx, makerspace=world.space, user=world.member, configuration=config, integration_generation=1, integration_identity="i",
             code_digest=notification_proofs.digest(code), expires_at=end, consented_at=case.bounds[0], consent_version="1")
        seen.clear()
        freeze(patch, at)
        invoke(NS())
        assert (seen == [config.pk]) is live, (case.name, at)  # strict: the expiry instant is already dead


def consent(invoke, case, patch):
    from apps.integrations import notification_whatsapp_consent as module
    from apps.integrations.messaging.protections import recipient_hash
    from apps.integrations.models import ChannelConfiguration
    from apps.integrations.models_endpoints import NotificationEndpoint
    from apps.integrations.models_messaging_consent import MessagingSuppression
    patch.setattr(module, "configuration_sender_key", lambda config: "census-sender-" + config.sender)
    at = case.bounds[1]
    for stamp_at, lifted in ((at, True), (at + EDGE, False)):
        world = mk_world(case)
        config = fill(ChannelConfiguration, world.ctx, makerspace=world.space, channel="whatsapp", provider="twilio")
        config.sender = uuid4().hex[:8]
        endpoint = fill(NotificationEndpoint, world.ctx, makerspace=world.space, user=world.member, configuration=config, destination="+14155550123")
        sender_key = "census-sender-" + config.sender
        row = fill(MessagingSuppression, channel="whatsapp", sender_key=sender_key, recipient_hash=recipient_hash("phone", endpoint.destination), reason="inbound_stop")
        stamp(row, created_at=stamp_at)
        freeze(patch, at)
        invoke(config, endpoint)
        assert (MessagingSuppression.objects.get(pk=row.pk).lifted_at is not None) is lifted, (case.name, stamp_at)  # created_at <= received_at is lifted


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("integrations.mail_providers.chunks", "_phase", phase),
    _case("integrations.notification_telegram_callbacks", "handle_start", handle_start),
    _case("integrations.notification_whatsapp_consent", "record_proof_consent", consent),
))
DATABASE_CASES = set(CASES)
