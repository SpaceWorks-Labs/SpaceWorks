"""Reserve event campaign intents inside the durable batch transaction.

Without a saved choice, email stays with the campaign worker. Its cursor covers every
audience account, including those without verified email, and commits with their envelopes.
The personal outbox recovers broker loss after commit without duplicating email.
"""
from celery import shared_task
from django.db import transaction
from apps.integrations.broadcasts_preferences import has_personal_choice
from apps.integrations.notification_links import local_link

SKIPPED_CHANNELS = ("email",)
EMAIL_RESERVATION = "campaign_email_pipeline"


def enqueue_channels(campaign_id):
    # Compatibility for callers from before fan-out joined the durable worker.
    from apps.integrations.broadcasts_worker import enqueue
    enqueue("event_broadcast", campaign_id)


def campaign_revision(campaign):
    """`delivery_revision` reads the encrypted body and is a strict events entry. The integrations worker
    (broadcast_batch, a delivery prepare) has no admission, so it takes one for exactly this event (decision 583)."""
    from apps.encryption.events_admission import strict_active, strict_scope
    from .notice_admission import run_admitted
    from .programme.broadcast_preview import delivery_revision
    if strict_active():
        return delivery_revision(campaign)
    with strict_scope(fresh=True):
        return run_admitted(campaign.event, lambda: delivery_revision(campaign))


def emit_channels(campaign, account):
    from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
    from apps.integrations.notification_outbox import emit
    from apps.integrations.reminder_routing import lock_delivery_envelopes
    from .broadcasts import render_recipient
    revision = campaign_revision(campaign)
    if revision is None:  # the event or its module is gone: nothing is reserved
        return
    values = render_recipient(campaign, account)
    if values is None:  # The person left the audience after the batch selected them.
        return
    with transaction.atomic():
        lock_delivery_envelopes(makerspace_ids=(campaign.makerspace_id,))
        envelope = emit(
            makerspace=campaign.makerspace, recipient=account, feature="events", stream="events",
            event="broadcast", audience="member", dedup_key=f"ev:broadcast:{campaign.pk}:{account.pk}",
            source_kind="events.broadcast", source_id=str(campaign.pk), revision=revision, subject=campaign,
            context={"campaign_id": campaign.pk, "event_id": campaign.event_id},
            rendered={"subject": values["subject"], "text": values["text_body"], "html": values.get("html_body", ""),
                      "link": local_link(campaign.makerspace, "member")},
        )
        # Saved selections (including fallback) belong wholly to the resolver.
        # Only the default legacy route reserves email, preventing double sends.
        skipped = () if has_personal_choice(campaign.makerspace, account, "events") else SKIPPED_CHANNELS
        if skipped:
            lock_delivery_envelopes(envelopes=NotificationEnvelope.objects.filter(
                pk=envelope.pk, makerspace=campaign.makerspace))
        for channel in skipped:
            NotificationDelivery.objects.get_or_create(envelope=envelope, channel=channel, defaults={
                "makerspace": campaign.makerspace, "target_key": channel, "provider": "builtin",
                "state": "skipped", "last_error": EMAIL_RESERVATION})


def legacy_email_eligible(campaign, account):
    """Keep the reserved route stable while rechecking saved choices on retries."""
    from apps.integrations.models_contract import NotificationEnvelope
    from apps.integrations.notification_resolution import resolve
    envelope = NotificationEnvelope.objects.filter(
        makerspace=campaign.makerspace, recipient=account,
        dedup_key=f"ev:broadcast:{campaign.pk}:{account.pk}").first()
    reserved = envelope and envelope.deliveries.filter(
        channel="email", state="skipped", last_error=EMAIL_RESERVATION).exists()
    # An envelope without a reservation owns email even if its choice is later removed.
    if envelope and not reserved:
        return False
    if not has_personal_choice(campaign.makerspace, account, "events"):
        return True
    if not reserved:
        return False
    # A choice saved after legacy dispatch must also govern that pending email.
    # A failed selected channel permits fallback only when both policies allow it.
    other = envelope.deliveries.exclude(channel="email")
    fallback = (other.exists() and not other.filter(state__in={"accepted", "sent", "delivered", "read"}).exists()
                and not other.filter(state="retrying").exists())
    return any(target.channel == "email" for target in resolve(envelope, fallback=fallback))


@shared_task
def event_broadcast_channels(campaign_id, cursor=0):
    # Already queued legacy tasks must use the persisted campaign cursor too. This is an events task, so it
    # runs in the strict scope with no caller: the batch reads the encrypted body and writes envelopes under one
    # live system admission for the campaign's event (decision 1232). A gone event or module sends nothing.
    from apps.integrations.broadcasts_worker import broadcast_batch
    from .models_broadcasts import EventBroadcast
    from .notice_admission import run_admitted
    campaign = EventBroadcast.objects.select_related("event").filter(pk=campaign_id).first()
    if campaign is None:
        return None
    return run_admitted(campaign.event, lambda: broadcast_batch("event_broadcast", campaign_id))


def personal_source_eligible(envelope):
    """G installs this adapter for events.broadcast in the source registry."""
    from django.http import Http404
    from rest_framework.exceptions import APIException
    from apps.notifications.inbox import eligible_owner
    from .broadcasts import authorize, registrations
    from .models_broadcasts import EventBroadcast
    if not str(envelope.source_id).isdigit():
        return False
    campaign = EventBroadcast.objects.select_related("event__makerspace", "created_by").filter(
        pk=envelope.source_id, makerspace_id=envelope.makerspace_id).first()
    if (campaign is None or campaign.status not in {"queued", "sending", "sent", "failed"}
            or envelope.revision != campaign_revision(campaign)
            or envelope.context.get("campaign_id") != campaign.pk
            or envelope.context.get("event_id") != campaign.event_id):
        return False
    try:
        authorize(campaign, campaign.created_by)
    except (APIException, Http404):  # 1204: a sender with no staff standing left is a 404, still a refusal
        return False
    return (eligible_owner(campaign.makerspace, envelope.recipient_id)
            and registrations(campaign).filter(member_id=envelope.recipient_id).exists())
