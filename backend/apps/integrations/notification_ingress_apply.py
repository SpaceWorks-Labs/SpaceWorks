"""Replay authenticated facts only into exact canonical installation/mapping targets."""
from dataclasses import replace
from types import SimpleNamespace

from .models_contract import NotificationDelivery
from .models_endpoints import ChannelConfiguration
from .notification_provider_references import retired_target_known
from .notification_providers import CallbackEvent, EndpointProof
from .notification_wa_callback_apply import apply_whatsapp_callback
from .reminder_routing import lock_delivery_envelopes


def apply(receipt, data):
    if receipt.transport == "legacy":
        return legacy(receipt, data)
    config = ChannelConfiguration.objects.filter(pk=receipt.configuration_id).first()
    if config is None:
        # Purge/module removal cannot resurrect endpoint authority. Durable STOP
        # has already committed; terminal facts can still settle surviving rows.
        values = data.get("event", {})
        from apps.makerspaces.models import Makerspace
        tenant = Makerspace.objects.filter(pk=receipt.makerspace_reference).first()
        if tenant is not None and values.get("state") and not values.get("proof"):
            from .notification_delivery import apply_callback
            previous = SimpleNamespace(makerspace=tenant, channel=receipt.channel,
                provider=receipt.provider, generation=receipt.generation,
                integration_identity=receipt.integration_identity, sender_key=receipt.sender_key)
            from apps.tenant_migration.gate_runtime import tenant_write
            with tenant_write(tenant.pk):
                event = CallbackEvent(**values)
                if receipt.channel == "whatsapp":
                    return _whatsapp_status(receipt, previous, event, data)
                apply_callback(previous, event, observation=data.get("protection"))
        return receipt.protection_applied
    # A retired verifier proves its old generation, never the new configuration.
    config.generation, config.integration_identity = receipt.generation, receipt.integration_identity
    config.provider, config.sender_key = receipt.provider, receipt.sender_key
    values = dict(data["event"])
    if values.get("proof"):
        values["proof"] = EndpointProof(**values["proof"])
    event = CallbackEvent(**values)
    if data.get("inbound_at"):
        event = replace(event, inbound=False)
    from .notification_proofs import apply_verified_event
    from .notification_delivery import apply_callback
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(config.makerspace_id):
        if event.state and receipt.channel == "whatsapp":
            return _whatsapp_status(receipt, config, event, data)
        try:
            from .notification_whatsapp_consent import proof_receipt
            from .notification_callback_times import provider_time
            with proof_receipt(receipt.received_at):
                result = apply_verified_event(config, event,
                    decision_at=provider_time(event.provider_timestamp or data.get("protection", {}).get("timestamp"))
                        or receipt.received_at, observation=data.get("protection"))
        except Exception as exc:
            from rest_framework.exceptions import ValidationError
            if event.proof and isinstance(exc, ValidationError):
                return True  # Authenticated but invalid/expired proof; never create authority.
            raise
        if event.state:
            apply_callback(config, event, observation=data.get("protection"))
        if data.get("inbound_at") and not event.opt_out:
            from django.utils.dateparse import parse_datetime
            from .notification_destination_events import live_destination
            moment = parse_datetime(data["inbound_at"])
            if moment:
                from apps.core.lock_order import lock_makerspaces
                lock_makerspaces((config.makerspace_id,), role="write")
                live_destination(config, event.identity_digest).filter(
                    last_inbound_at__isnull=True).update(last_inbound_at=moment)
                live_destination(config, event.identity_digest).filter(
                    last_inbound_at__lt=moment).update(last_inbound_at=moment)
        if event.state:
            rows = NotificationDelivery.objects.filter(makerspace_id=receipt.makerspace_id,
                channel=receipt.channel, provider=receipt.provider, integration_generation=receipt.generation,
                integration_identity=receipt.integration_identity, sender_key=receipt.sender_key)
            if event.delivery_id is not None:
                rows = rows.filter(pk=event.delivery_id)
                if event.delivery_attempt is not None and rows.filter(attempt_count__gt=event.delivery_attempt).exists():
                    return True
            if event.delivery_attempt is not None:
                rows = rows.filter(attempt_count=event.delivery_attempt)
            return rows.filter(provider_id=event.provider_id).exists() or retired_target_known(receipt, event)
        return bool(result or not event.proof)


def _whatsapp_status(receipt, config, event, data):
    return (apply_whatsapp_callback(config, event, observation=data.get("protection"), received_at=receipt.received_at)
            or retired_target_known(receipt, event))


def legacy(receipt, data):
    from .models_messaging_delivery import MessagingDelivery
    from .notification_ingress import mapped_delivery
    from .notification_callbacks import apply_callback, matches_provider_callback
    if data["kind"] == "inbound":
        from .notification_legacy_ingress import inbound
        return inbound(receipt, data)
    from .notification_legacy_ingress import referenced_row
    referenced, signed_attempt, signed_config_id = referenced_row(receipt, data)
    canonical = NotificationDelivery.objects.filter(channel=receipt.channel, provider=receipt.provider,
        sender_key=receipt.sender_key, provider_id=data.get("message_id") or "__missing__")
    if receipt.makerspace_reference:
        canonical = canonical.filter(makerspace_id=receipt.makerspace_reference)
    matches = [referenced] if referenced else list(canonical[:2])
    if len(matches) > 1:
        return False
    rows = MessagingDelivery.objects.filter(channel=receipt.channel, provider=receipt.provider,
        sender_key=receipt.sender_key)
    if receipt.makerspace_reference:
        rows = rows.filter(makerspace_id=receipt.makerspace_reference)
    old = rows.filter(provider_message_id=data.get("message_id") or "__missing__").first()
    opaque = str(data.get("delivery_id", ""))
    if old is None and receipt.provider == "meta" and opaque.isascii() and opaque.isdigit() and len(opaque) <= 19:
        old = rows.filter(pk=int(opaque)).first()
    if matches:
        delivery = matches[0]
        attempt = signed_attempt if referenced else delivery.attempt_count
    else:
        delivery = mapped_delivery(old.pk) if old else None
        attempt = old.attempts if old else 0
    if delivery is None:
        from .models_cutover import NotificationProviderReference
        references = NotificationProviderReference.objects.filter(provider=receipt.provider,
            sender_key=receipt.sender_key, provider_id=data.get("message_id"), ambiguous=False)
        if receipt.makerspace_reference:
            references = references.filter(makerspace_reference=receipt.makerspace_reference)
        reference = references.first()
        if reference:
            delivery = NotificationDelivery.objects.filter(pk=reference.delivery_reference,
                makerspace_id=reference.makerspace_reference, channel=receipt.channel,
                integration_generation=reference.generation).first()
            if delivery is None:
                return receipt.protection_applied  # Retired target; facts remain in the journal.
            attempt = reference.attempt
    if (delivery is None or delivery.sender_key != receipt.sender_key or delivery.provider != receipt.provider
            or delivery.channel != receipt.channel
            or (receipt.makerspace_reference and delivery.makerspace_id != receipt.makerspace_reference)):
        return False
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(delivery.makerspace_id):
        state = {"queued": "accepted", "sending": "accepted", "undelivered": "failed"}.get(
            data.get("status"), data.get("status", ""))
        if receipt.channel == "whatsapp":
            config = SimpleNamespace(makerspace=delivery.makerspace, channel=delivery.channel,
                provider=delivery.provider, generation=delivery.integration_generation,
                integration_identity=delivery.integration_identity, sender_key=delivery.sender_key, pk=signed_config_id)
            callback_attempt = attempt if referenced or not matches else None
            return apply_whatsapp_callback(config, CallbackEvent(provider_id=data["message_id"], state=state,
                delivery_id=delivery.pk, delivery_attempt=callback_attempt), observation=data)
        rows = NotificationDelivery.objects.filter(pk=delivery.pk,
            makerspace_id=delivery.makerspace_id, channel=receipt.channel, provider=receipt.provider,
            sender_key=receipt.sender_key, integration_generation=delivery.integration_generation,
            integration_identity=delivery.integration_identity)
        lock_delivery_envelopes(rows, makerspace_ids=(delivery.makerspace_id,))
        delivery = rows.select_for_update().first()
        if delivery is None:
            return False
        if delivery.attempt_count > attempt:
            return True  # Authenticated fact for an older attempt; leave the current identity alone.
        if delivery.attempt_count != attempt and referenced is None:
            return False
        if not matches_provider_callback(delivery, attempt, data["message_id"]):
            return False
        config = SimpleNamespace(makerspace=delivery.makerspace, channel=delivery.channel, provider=delivery.provider,
            generation=delivery.integration_generation, integration_identity=delivery.integration_identity, sender_key=delivery.sender_key)
        apply_callback(config, CallbackEvent(provider_id=data["message_id"], delivery_id=delivery.pk,
            delivery_attempt=attempt, state=state),
            observation=data)
        if data.get("billed_segments") is not None:
            NotificationDelivery.objects.filter(pk=delivery.pk).update(billed_segments=data["billed_segments"])
    return True
