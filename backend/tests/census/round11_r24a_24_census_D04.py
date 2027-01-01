"""Round 24A shard 24 (decisions 627, 760, 898): media grant issue lifetime.

``notification_media.issue_grant`` stores ``expires_at = now + 10 minutes`` ELAPSED (never a local-day rounding) for a real WhatsApp delivery with its real endpoint and a real ``PaymentDocument``; the
reference discovery, liveness and credential parsing are the only collaborators replaced.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.round11_r24a_10_census_D04 import grant_world
from tests.census.scenarios_census_D04 import key


def issue(invoke, case, patch):
    from apps.integrations import notification_media as module
    from apps.integrations import notification_wa_twilio_config
    from apps.integrations.models import ChannelConfiguration
    from apps.integrations.models_contract import NotificationDelivery
    from apps.integrations.models_endpoints import NotificationEndpoint
    from apps.integrations.models_notification_media import NotificationMediaGrant
    patch.setattr(notification_wa_twilio_config, "validate_credentials", lambda creds, *_rest, **_more: NS(public_base_url="https://census.example.test"))
    patch.setattr(module, "live_delivery", lambda delivery: True)
    patch.setattr(module, "media_source_for", lambda ref: NS(media_field="document"))
    patch.setattr(module, "authorized_attachment", lambda *a, **k: NS(makerspace_id=k["makerspace_id"], storage_makerspace_id=k["makerspace_id"]))
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        world, grant, _token = grant_world(case, expires_at=case.bounds[1])
        config = fill(ChannelConfiguration, world.ctx, makerspace=world.space, channel="whatsapp", provider="twilio")
        delivery = NotificationDelivery.objects.get(pk=grant.delivery_id)
        type(delivery.envelope).objects.filter(pk=delivery.envelope_id).update(recipient=world.member)  # the endpoint belongs to the envelope's recipient
        endpoint = fill(NotificationEndpoint, world.ctx, makerspace=world.space, user=world.member, configuration=config, channel="whatsapp", provider="twilio", destination="+14155550123")
        NotificationDelivery.objects.filter(pk=delivery.pk).update(channel="whatsapp", provider="twilio", endpoint=endpoint)
        delivery = NotificationDelivery.objects.get(pk=delivery.pk)
        reference = NS(document_id=grant.document_id, revision="r1")
        patch.setattr(module, "_discover", lambda current, reference=reference, space=world.space.pk: (reference, {space}))
        grant.delete()
        freeze(patch, at)
        url = invoke(delivery)
        issued = NotificationMediaGrant.objects.get(delivery=delivery)
        assert issued.expires_at == at + timedelta(minutes=10) and url.startswith("https://census.example.test"), (case.name, at)  # elapsed minutes


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((_case("integrations.notification_media", "issue_grant", issue),))
DATABASE_CASES = set(CASES)
