"""Account/tenant cleanup seams; sender protection and authenticated receipts survive."""
from django.apps import apps
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.core.lock_order import enter_pii_fence, lock_domain_parent, lock_makerspaces

from .models_cutover import NotificationCredentialVersion, NotificationIngress, NotificationLegacyMapping
from .models_contract import NotificationDelivery, NotificationEnvelope
from .models_endpoints import ChannelConfiguration, NotificationEndpoint, NotificationEndpointChallenge, WhatsAppTemplate
from .models_messaging_consent import MessagingConsent
from .models_messaging_delivery import MessagingDelivery
from .models_messaging_settings import (
    MakerspaceMessagingSettings, MessagingSenderCredential, MessagingSenderIdentity, WhatsAppTemplateBinding,
)
from .notification_cutover import guarded
from .reminder_routing import lock_delivery_envelopes, lock_notification_makerspaces


def lock_channel_purge_settings(makerspace, *channels):
    """Fence configuration and settings before any purge user or delivery locks."""
    from .messaging.locks import advisory_lock

    lock_notification_makerspaces((makerspace.pk,), role="lock_only")
    advisory_lock("messaging-settings")
    scope = {"makerspace": makerspace, "channel__in": channels}
    configs = ChannelConfiguration.objects.filter(**scope)
    identities = MessagingSenderIdentity.objects.filter(**scope)
    parents = [
        (configs, "makerspace_id"),
        (NotificationCredentialVersion.objects.filter(configuration__in=configs), "configuration__makerspace_id"),
        (WhatsAppTemplate.objects.filter(configuration__in=configs), "configuration__makerspace_id"),
        (identities, "makerspace_id"),
        (MessagingSenderCredential.objects.filter(identity__in=identities), "identity__makerspace_id"),
        (MakerspaceMessagingSettings.objects.all(), "makerspace_id"),
    ]
    if "whatsapp" in channels:
        parents.append((WhatsAppTemplateBinding.objects.all(), "makerspace_id"))
    for rows, tenant_field in parents:
        list(lock_domain_parent((makerspace.pk,), rows, role="pii_write", strength="key_share",
                                tenant_field=tenant_field).values_list("pk", flat=True))


@guarded(mutation=True)
@transaction.atomic
def prepare_channel_purge(makerspace, channel):
    """C calls before deleting channel/configuration/tenant rows, while its gate is held."""
    from .messaging.senders import retire_sender
    from .notification_sender import preserve_configuration
    configs = ChannelConfiguration.objects.filter(makerspace=makerspace, channel=channel)
    for config in configs.order_by("pk"):
        preserve_configuration(config, retired=True)
        config.enabled, config.personal_enabled, config.activation_hold = False, False, True
        config.save(update_fields=["enabled", "personal_enabled", "activation_hold"])
    versions = NotificationCredentialVersion.objects.filter(configuration__in=configs)
    versions.filter(makerspace_reference=makerspace.pk, retired_at=None).update(retired_at=timezone.now())
    # Retain callback provenance and clear the FK before deleting deliveries or endpoints.
    versions.update(configuration=None)
    for identity in MessagingSenderIdentity.objects.filter(makerspace=makerspace, channel=channel).order_by("pk"):
        retire_sender(identity)
        identity.makerspace = None
        identity.tenant_reference = makerspace.pk
        identity.save(update_fields=["makerspace", "tenant_reference"])
    # No phone/alias suppression or correlation/probe barrier is deleted here.


def lock_account_deliveries(user_ids, makerspace_id, *, purge_push):
    scope = {"makerspace_id": makerspace_id} if makerspace_id is not None else {}
    parents = NotificationEnvelope.objects.filter(recipient_id__in=user_ids, **scope)
    if purge_push:
        # Endpoint deletion also clears FKs on retained deliveries.
        endpoint_legs = NotificationDelivery.objects.filter(endpoint__user_id__in=user_ids,
            envelope__makerspace_id=F("makerspace_id"), **scope).order_by().values("envelope_id")
        parents = NotificationEnvelope.objects.filter(Q(recipient_id__in=user_ids) | Q(pk__in=endpoint_legs), **scope)
    if makerspace_id is not None:
        spaces = {makerspace_id}
    else:
        spaces = set(parents.order_by().values_list("makerspace_id", flat=True).distinct())
        if apps.is_installed("apps.notifications") and not purge_push:
            InboxRow = apps.get_model("notifications", "NotificationInboxRow")
            spaces.update(InboxRow.objects.filter(user_id__in=user_ids).order_by()
                          .values_list("makerspace_id", flat=True).distinct())
    if spaces:
        lock_makerspaces(spaces, role="pii_write", for_pii=True)
    else:
        enter_pii_fence(())
    parents = parents.filter(makerspace_id__in=spaces)
    parent_ids = lock_delivery_envelopes(envelopes=parents)
    deliveries = NotificationDelivery.objects.filter(envelope_id__in=parent_ids, **scope)
    list(deliveries.order_by("pk").select_for_update(of=("self",)).values_list("pk", flat=True))
    if purge_push:
        list(MessagingDelivery.objects.filter(user_id__in=user_ids, **scope).order_by("pk")
             .select_for_update(of=("self",)).values_list("pk", flat=True))
    return parent_ids, deliveries


@guarded(mutation=True)
@transaction.atomic
def scrub_account(user, makerspace_id=None, *, purge_push=False):
    """Use account IDs only: another account kind may share every contact field."""
    scope = {"makerspace_id": makerspace_id} if makerspace_id is not None else {}
    parent_ids, deliveries = lock_account_deliveries((user.pk,), makerspace_id, purge_push=purge_push)
    envelopes = NotificationEnvelope.objects.filter(recipient=user, pk__in=parent_ids, **scope)
    owned = deliveries.filter(envelope__in=envelopes)
    owned_delivery_ids = owned.values_list("pk", flat=True)
    owned.filter(state__in=["retrying", "held"]).update(
        state="skipped", retryable=False, last_error="account_removed", claim_until=None, next_attempt_at=None)
    if purge_push:
        # Reproduce endpoint SET_NULL while the affected deliveries are locked.
        endpoints = NotificationEndpoint.objects.filter(user=user, **scope)
        deliveries.filter(endpoint__in=endpoints).update(endpoint=None)
    if apps.is_installed("apps.notifications"):
        from apps.notifications.privacy import scrub_account as scrub_push
        scrub_push(user, makerspace_id, purge=purge_push)
    for envelope in envelopes.order_by("pk").iterator():
        envelope.message_body, envelope.context, envelope.routing_snapshot = "", {}, {}
        envelope.save(update_fields=["message_body", "context", "routing_snapshot"])
    proof_digests = set(NotificationEndpointChallenge.objects.filter(user=user, **scope).values_list("code_digest", flat=True))
    NotificationEndpointChallenge.objects.filter(user=user, **scope).delete()
    NotificationEndpoint.objects.filter(user=user, **scope, revoked_at=None).update(
        revoked_at=timezone.now(), verification_state="revoked")
    # Scrub only account-bound proofs. Provider facts and sender suppressions are
    # deployment history, shared with accounts/tenants using that physical sender.
    receipts = NotificationIngress.objects.all()
    scrubbed_receipts = []
    if makerspace_id is not None:
        receipts = receipts.filter(Q(makerspace_reference=makerspace_id) | Q(makerspace_reference=None))
    # Historical receipts may carry proof ownership only inside the encrypted payload.
    # Stream them without retaining the full journal in the queryset cache.
    for receipt in receipts.only("payload", "signed_user_id").order_by("pk").iterator(chunk_size=200):
        data = receipt.get_payload()
        proof = (data.get("event") or {}).get("proof")
        legacy_code = data.get("proof_code")
        from .notification_proofs import digest
        proof_code = proof.get("code", "") if proof else legacy_code
        owns_proof = bool(proof_code and digest(proof_code) in proof_digests)
        if (receipt.signed_user_id != user.pk and data.get("proof_user_id") != user.pk
                and not owns_proof):
            continue
        scrubbed_receipts.append(receipt.pk)
        if proof:
            data["event"]["proof"] = None
        data["proof_code"], data["proof_user_id"], data["destination"] = "", None, ""
        receipt.signed_user = None
        receipt.set_payload(data)
        receipt.save(update_fields=["payload", "signed_user"])
    NotificationLegacyMapping.objects.filter(canonical_model="NotificationIngress",
        canonical_id__in=scrubbed_receipts).update(snapshot="")
    consent_ids = MessagingConsent.objects.filter(user=user, **scope).values_list("pk", flat=True)
    old_delivery_ids = MessagingDelivery.objects.filter(user=user, **scope).values_list("pk", flat=True)
    NotificationLegacyMapping.objects.filter(
        Q(legacy_model="MessagingConsent", legacy_id__in=consent_ids)
        | Q(legacy_model="MessagingDelivery", legacy_id__in=old_delivery_ids)
        | Q(canonical_model="NotificationDelivery", canonical_id__in=owned_delivery_ids)).update(snapshot="")
    from apps.audit.services import record
    record(user, "notification.account_scrubbed", makerspace=envelopes.first().makerspace if envelopes.exists() else None,
        meta={"fields": ["message_body", "context", "routing_snapshot", "proof", "snapshot", "inbox", "push_children"]})


@guarded(mutation=True)
@transaction.atomic
def prepare_tenant_purge(makerspace):
    lock_channel_purge_settings(makerspace, "sms", "whatsapp")
    for channel in ("sms", "whatsapp"):
        prepare_channel_purge(makerspace, channel)
    # The graph deletes addressed legs first, then cascades through every remaining envelope.
    deliveries = NotificationDelivery.objects.filter(makerspace=makerspace)
    lock_delivery_envelopes(envelopes=NotificationEnvelope.objects.filter(makerspace=makerspace), for_delete=True)
    list(deliveries.order_by("pk").select_for_update().values_list("pk", flat=True))
    NotificationLegacyMapping.objects.filter(makerspace=makerspace).update(snapshot="")
    for receipt in NotificationIngress.objects.filter(makerspace_reference=makerspace.pk):
        data = receipt.get_payload()
        if data.get("event"):
            data["event"]["proof"] = None
        data["proof_code"], data["proof_user_id"], data["destination"] = "", None, ""
        receipt.signed_user = None
        receipt.set_payload(data)
        receipt.save(update_fields=["payload", "signed_user"])
