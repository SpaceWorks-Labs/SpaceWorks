"""Email-bound invitations disclose no admission credential to the mail outbox."""

from django.utils.translation import gettext
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.staff_identity import account_q
from apps.accounts.models import User
from apps.audit.services import record
from apps.integrations.dispatch_outbox import dispatch_email
from apps.integrations.delivery_sources import DeliverySource, register
from apps.integrations.delivery_content import render
from apps.makerspaces.guards import require_module
from apps.makerspaces.website_directory import public_url
from . import event_authority
from .event_permissions import MANAGE_INVITATIONS
from .invites import create_invite, code_digest
from .models import Event, EventInvite
from .services_broadcasts import locked_event


def _email_navigation_available(event):
    # Match public detail visibility; email-bound admission does not grant page access.
    return (event.is_public and event.page_state == Event.PageState.LIVE
            and event.status == Event.Status.PUBLISHED and event.ends_at >= timezone.now())


@transaction.atomic
def bulk_invites(event, actor, emails, expires_at=None, send_email=True):
    payload = serializers.ListField(child=serializers.EmailField(), min_length=1, max_length=200).run_validation(emails)
    payload = list(dict.fromkeys(email.strip().lower() for email in payload))
    event = locked_event(event, actor, strength="update")
    actor = event._broadcast_actor
    event_authority.require(actor, event, MANAGE_INVITATIONS)
    if send_email:
        require_module(event.makerspace, "email")
        if not _email_navigation_available(event):
            raise serializers.ValidationError({
                "send_email": gettext("Email invitations require a public, published event that has not ended. Turn off email delivery to add only the allowlist."),
            })
    live = set(EventInvite.objects.filter(
        event=event, makerspace=event.makerspace, revoked_at__isnull=True, uses__lt=F("max_uses"),
        email_digest__in=[code_digest(address, "email") for address in payload],
    ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())).values_list("email_digest", flat=True))
    added = 0
    for address in payload:
        if code_digest(address, "email") in live:
            continue
        invite, _code = create_invite(event, actor=actor, email=address, expires_at=expires_at)
        added += 1
        if send_email:
            account = User.objects.filter(account_q(), email__iexact=address).first()
            dispatch_email(makerspace=event.makerspace, to_email=address, subject=gettext("Event invitation"),
                           text_body="", stream="events", event="invitation", feature="events", audience="requester",
                           recipient_id=account.pk if account else None, source_kind="event_invitation",
                           source_id=invite.pk, source_metadata={"actor_id": actor.pk})
    if added:
        record(actor, "event.invitations_added", makerspace=event.makerspace, target=event,
               meta={"count": added, "email_requested": send_email})
    return added


def prepare_invitation(log):
    import hmac
    from django.http import Http404
    from rest_framework.exceptions import APIException
    invite = EventInvite.objects.select_related("event__makerspace").filter(
        pk=log.source_id, makerspace_id=log.makerspace_id, event__makerspace_id=log.makerspace_id,
    ).first()
    if (not invite or invite.makerspace_id != invite.event.makerspace_id or invite.revoked_at or invite.uses >= invite.max_uses
            or invite.expires_at and invite.expires_at <= timezone.now()
            or not hmac.compare_digest(invite.email_digest, code_digest(log.to_email, "email"))):
        return False
    actor = User.objects.filter(pk=log.source_metadata.get("actor_id")).first()
    try:
        event_authority.require(actor, invite.event, MANAGE_INVITATIONS)
        from .invites import require_feature
        require_feature(invite.event, "events.invites")
    except (APIException, Http404):  # 1204: a sender with no staff standing left is a 404, still a refusal
        return False
    event = invite.event
    if not _email_navigation_available(event):
        return False
    from .capacity import effective_registration_cutoff
    cutoff = effective_registration_cutoff(event)
    # It asks the reader to register: not sent when registration closed while it waited.
    if cutoff and cutoff <= timezone.now() and log.created_at < cutoff:
        return False
    render(log, subject=gettext("You're invited: {title}").format(title=event.title),
           text_body=(gettext("You're invited to {title}. Sign in and verify your email to register.\n{url}").format(
               title=event.title, url=public_url(event.makerspace, "events", event.public_token))))
    return True


def register_invitations():
    register("event_invitation", DeliverySource(prepare_invitation, digestible=False))
