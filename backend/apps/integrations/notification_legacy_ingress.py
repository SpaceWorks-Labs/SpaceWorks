"""Compatibility URLs resolve signed canonical references and account-link nonces."""

from django.core import signing
from django.db import transaction
from django.utils.crypto import salted_hmac

from apps.core.lock_order import lock_domain_parent

from .models_contract import NotificationDelivery
from .models_endpoints import ChannelConfiguration, NotificationEndpointChallenge
from .notification_providers import CallbackEvent, EndpointProof
from .notification_wa_meta_reference import SALT


def referenced_row(receipt, data):
    value = data.get("client_reference", "")
    if receipt.provider != "meta" or not isinstance(value, str) or not 0 < len(value) <= 512:
        return None, None, None
    try:
        config_id, generation, delivery_id, attempt = signing.loads(value, salt=SALT)
    except (signing.BadSignature, ValueError, TypeError):
        return None, None, None
    if any(type(v) is not int or v < 1 or v > 9223372036854775807 for v in [config_id, generation, delivery_id, attempt]):
        return None, None, None
    rows = NotificationDelivery.objects.filter(pk=delivery_id, channel=receipt.channel,
        provider=receipt.provider, sender_key=receipt.sender_key, integration_generation=generation)
    if receipt.makerspace_reference:
        rows = rows.filter(makerspace_id=receipt.makerspace_reference)
    row = rows.first()
    if row is None:
        return None, None, None
    # The signed reference names the endpoint's original installation, including
    # after endpoint revocation. A different installation cannot borrow its row.
    if row.endpoint_id and row.endpoint.configuration_id != config_id:
        return None, None, None
    return row, attempt, config_id


def inbound(receipt, data):
    if receipt.channel != "whatsapp" or receipt.provider != "meta" or not data.get("destination"):
        return receipt.protection_applied
    from apps.accounts.models import User
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    from apps.tenant_rls.context import tenant_context
    from .messaging.locks import lock_whatsapp_sender
    from .notification_proofs import digest
    from .notification_wa_window import inbound_time
    from .reminder_routing import lock_notification_makerspaces
    configs = ChannelConfiguration.objects.filter(channel="whatsapp", provider="meta", sender_key=receipt.sender_key)
    if receipt.makerspace_reference:
        configs = configs.filter(makerspace_id=receipt.makerspace_reference)
    number, code = data["destination"], data.get("proof_code", "")
    moment = inbound_time(data.get("timestamp"))
    # Sender-level STOP protection already committed in ingress protect(), outside
    # any tenant gate. Per-tenant endpoint effects skip a frozen tenant; the receipt
    # then stays held in the journal so recovery applies that tenant part later.
    counts = {"skipped": 0}
    with transaction.atomic():
        admitted = []
        for config in configs.order_by("makerspace_id"):
            with fanout_tenant_write(config.makerspace_id, operation="notification_legacy_inbound",
                                     counts=counts) as permitted:
                if not permitted:
                    continue
                admitted.append(config)
        if admitted:
            # Admission's advisory locks stay held by the outer transaction.
            # Bulk locking must see exactly the tenants that passed admission.
            tenant_ids = tuple(config.makerspace_id for config in admitted)
            with tenant_context(tenant_ids, label="notification_legacy_inbound"):
                lock_whatsapp_sender(receipt.sender_key, makerspace_ids=tenant_ids)
                lock_notification_makerspaces(tenant_ids, role="write", for_pii=bool(code))
                parents = configs.filter(pk__in=[config.pk for config in admitted])
                locked_ids = set(lock_domain_parent(tenant_ids, parents, role="write", strength="key_share")
                                 .values_list("pk", flat=True))
                if code:
                    owners = NotificationEndpointChallenge.objects.filter(configuration_id__in=locked_ids,
                        code_digest=digest(code)).values("user_id")
                    list(User.objects.filter(pk__in=owners).order_by("pk").select_for_update().values_list("pk", flat=True))
            for config in admitted:
                if config.pk in locked_ids:
                    with tenant_context(config.makerspace_id, label="notification_legacy_inbound"):
                        _apply_inbound(receipt, data, config, number, code, moment)
    return receipt.protection_applied and not counts["skipped"]


def _apply_inbound(receipt, data, config, number, code, moment):
    from .notification_proofs import apply_verified_event, digest
    from .notification_whatsapp_consent import proof_receipt
    from .notification_callback_times import provider_time
    from .notification_destination_events import live_destination
    from rest_framework.exceptions import ValidationError
    identity = salted_hmac("notification.endpoint.identity.v1",
        f"{config.pk}:{config.generation}:{number}", algorithm="sha256").hexdigest()
    proof = None
    if code and NotificationEndpointChallenge.objects.filter(configuration=config,
            integration_generation=config.generation, code_digest=digest(code)).exists():
        proof = EndpointProof(code, number, config.integration_identity, number, private=True)
    with transaction.atomic(), proof_receipt(receipt.received_at):
        try:
            apply_verified_event(config, CallbackEvent(identity_digest=identity,
                opt_out=bool(data.get("stop")), proof=proof),
                decision_at=provider_time(data.get("timestamp")) or receipt.received_at)
        except ValidationError:
            # An expired nonce is a rejected proof, never a reason to replay it.
            return
        if moment and not data.get("stop"):
            live_destination(config, identity).filter(last_inbound_at__isnull=True).update(last_inbound_at=moment)
            live_destination(config, identity).filter(last_inbound_at__lt=moment).update(last_inbound_at=moment)
