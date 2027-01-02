"""Round 24A shard 19 (decisions 627, 760, 898): WhatsApp (Meta) inbound proof matching by SIGNED provider time.

``notification_wa_meta_callbacks.verified_item_event`` finds a pending chat-binding challenge created strictly before ``provider_event_time + 1 s`` (``created_at < moment + 1 s``); the event time is the
provider's whole epoch seconds clamped to the clock (never receipt time), so a challenge created one microsecond before that limit is matched and one created AT it is not.
"""
import secrets
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def callback(invoke, case, patch):
    from apps.integrations import notification_proofs
    from apps.integrations import notification_wa_meta_callbacks as module
    from apps.integrations.models import ChannelConfiguration
    from apps.integrations.models_endpoints import NotificationEndpointChallenge
    end = case.bounds[1]
    epoch = int(end.timestamp())
    limit = end + timedelta(seconds=1)
    for created, matched in ((limit - EDGE, True), (limit, False)):
        world = mk_world(case)
        config = fill(ChannelConfiguration, world.ctx, makerspace=world.space, channel="whatsapp", provider="meta", generation=1)
        code = secrets.token_urlsafe(32)
        row = {"from": "14155550123", "id": "wamid.census", "timestamp": str(epoch), "text": code}
        patch.setattr(module, "destination", lambda value: "+" + str(value))
        patch.setattr(module, "destination_digest", lambda configuration, number: "digest")
        patch.setattr(module, "message_text", lambda item: item["text"])
        challenge = fill(NotificationEndpointChallenge, world.ctx, makerspace=world.space, user=world.member, configuration=config, integration_generation=config.generation,
                         integration_identity="i", code_digest=notification_proofs.digest(code), expires_at=end + timedelta(days=1), consented_at=case.bounds[0], consent_version="1")
        stamp(challenge, created_at=created)
        freeze(patch, end + timedelta(seconds=30))  # the receipt clock is later than the signed event time: only the provider time counts
        event = invoke(config, "messages", row)
        assert (event is not None and event.proof is not None) is matched, (case.name, created)


def callback_request(invoke, case, patch):
    from apps.integrations import notification_proofs
    from apps.integrations import notification_wa_meta_callbacks as module
    from apps.integrations.models import ChannelConfiguration
    from apps.integrations.models_endpoints import NotificationEndpointChallenge
    end = case.bounds[1]
    epoch = int(end.timestamp())
    limit = end + timedelta(seconds=1)
    for created, matched in ((limit - EDGE, True), (limit, False)):
        world = mk_world(case)
        config = fill(ChannelConfiguration, world.ctx, makerspace=world.space, channel="whatsapp", provider="meta", generation=1)
        code = secrets.token_urlsafe(32)
        row = {"from": "14155550123", "id": "wamid.census", "timestamp": str(epoch), "text": code}
        patch.setattr(module, "verified_payload", lambda configuration, request: {})
        patch.setattr(module, "items", lambda configuration, payload: [("messages", row)])
        patch.setattr(module, "destination", lambda value: "+" + str(value))
        patch.setattr(module, "destination_digest", lambda configuration, number: "digest")
        patch.setattr(module, "message_text", lambda item: item["text"])
        challenge = fill(NotificationEndpointChallenge, world.ctx, makerspace=world.space, user=world.member, configuration=config, integration_generation=config.generation,
                         integration_identity="i", code_digest=notification_proofs.digest(code), expires_at=end + timedelta(days=1), consented_at=case.bounds[0], consent_version="1")
        stamp(challenge, created_at=created)
        freeze(patch, end + timedelta(seconds=30))  # the receipt clock is later than the signed event time: only the provider time counts
        event = invoke(config, NS(meta_item_index=0))
        assert (event is not None and event.proof is not None) is matched, (case.name, created)


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((_case("integrations.notification_wa_meta_callbacks", "verified_item_event", callback),))
DATABASE_CASES = set(CASES)


# The registry no longer counts this function; its proof is kept and still runs
# (test_moved_time_rules_de_census_D04).
CASES["apps/integrations/notification_wa_meta_callbacks.py::callback_event"] = _case(
    "integrations.notification_wa_meta_callbacks", "callback_event", callback_request)[1]
DATABASE_CASES.add("apps/integrations/notification_wa_meta_callbacks.py::callback_event")
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/integrations/notification_wa_meta_callbacks.py::callback_event",  # the clock is read by verified_item_event
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
