"""Round 24A shard 26 (decisions 627, 760, 898): Twilio WhatsApp inbound time.

``notification_wa_twilio_views.TwilioWhatsAppWebhookView.post`` timestamps an inbound event by the SIGNED provider time (whole epoch seconds), never the receipt time, clamped to the clock: a provider time
in the past is kept, one within the allowed skew ahead of the clock (``MAX_SKEW_SECONDS``) is clamped to ``now``, one beyond it is dropped (``inbound_at`` None); with no provider time the receipt clock is used.
The signature check and the ingress store are the only collaborators replaced (their own proofs live elsewhere).
"""
from datetime import UTC, datetime
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def twilio(invoke, case, patch):
    from apps.integrations import notification_ingress, notification_sender
    from apps.integrations import notification_wa_twilio_views as module
    from apps.integrations.notification_providers import CallbackEvent
    from apps.integrations.notification_wa_window import MAX_SKEW_SECONDS
    seen = []
    config = NS(pk=1, generation=1)
    patch.setattr(notification_sender, "callback_configurations", lambda makerspace_id, provider, generation: [config])
    patch.setattr(module, "TwilioWhatsAppProvider", lambda candidate: NS(verify_callback=lambda request: CallbackEvent(state="received")))
    patch.setattr(notification_ingress, "accept_callback", lambda cfg, event, **kw: seen.append(kw["inbound_at"]))
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        whole = int(at.timestamp())
        for stamp, expected in ((whole - 60, datetime.fromtimestamp(whole - 60, UTC).isoformat()), (whole + MAX_SKEW_SECONDS, at.isoformat()), (whole + MAX_SKEW_SECONDS + 1, None), (None, at.isoformat())):
            params = {"MessageSid": "SM1", "From": "whatsapp:+14155550123"}
            if stamp is not None:
                params["Timestamp"] = str(stamp)
            invoke(module.TwilioWhatsAppWebhookView(), NS(POST=params), 1, 1, "inbound")
            assert seen[-1] == expected, (case.name, at, stamp, seen[-1])  # signed provider time, clamped to the clock


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((_case("integrations.notification_wa_twilio_views", "TwilioWhatsAppWebhookView.post", twilio),))
DATABASE_CASES = set(CASES)
