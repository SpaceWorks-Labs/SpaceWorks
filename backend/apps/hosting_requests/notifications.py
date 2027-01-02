"""Platform email for hosting requests.

Every message is platform mail (no tenant, never gated by a tenant's ``email`` module),
sent synchronously with ``persist_body=False`` because most of them embed a live bearer
link. Mail to the applicant carries ``source_kind="hosting_request"`` so the retention
sweep can delete those ``EmailLog`` rows together with the request's personal details.
A send failure is logged and swallowed: mail never rolls back or breaks a transition.
"""

import logging
from urllib.parse import urlencode

from django.db import transaction
from django.urls import reverse
from django.utils.translation import gettext

from apps.accounts.models import User
from apps.hosting_requests.availability import public_base_url
from apps.integrations.delivery_sources import DeliverySource, register
from apps.integrations.dispatch import dispatch_email
from apps.makerspaces.local_time import clock_text
from config.locale_resolution import override_for

logger = logging.getLogger(__name__)

SOURCE_KIND = "hosting_request"
LINK_EVENTS = ("hosting_request_verify", "hosting_request_changes_requested")


def _first_delivery_only(log):
    # The body is never stored, so a retry of a stored row would send an empty
    # message. Only the in-memory first delivery carries content.
    return bool(log.text_body or log.html_body)


def register_delivery_source():
    register(SOURCE_KIND, DeliverySource(_first_delivery_only, digestible=False))


def status_link(raw_token):
    return f"{public_base_url()}/hosting/request#{urlencode({'token': raw_token})}"


def invite_link(raw_token):
    return f"{public_base_url()}/hosting/invite#{urlencode({'token': raw_token})}"


def _send(row_id, *, to_email, subject, text_body, event, audience, applicant=True):
    try:
        from apps.integrations.operational_notice_settings import render_governance
        message = render_governance(event, subject=subject, body=text_body)
        log = dispatch_email(
            to_email=to_email, subject=message["subject"], text_body=message["text"], makerspace=None,
            connection="platform", stream="governance", event=event, audience=audience,
            persist_body=False, sync=True,
            source_kind=SOURCE_KIND if applicant else "",
            source_id=row_id if applicant else None,
        )
        return getattr(log, "status", "unavailable")
    except Exception:
        # No exception text: provider failures can carry credentials or addresses.
        logger.warning(f"{event}_failed", extra={"hosting_request_id": row_id})
        if applicant and event in LINK_EVENTS:
            from apps.integrations.models_email import EmailLog

            EmailLog.objects.create(source_kind=SOURCE_KIND, source_id=row_id, event=event,
                                    stream="governance", audience=audience, connection_kind="platform",
                                    status=EmailLog.Status.FAILED, error="hosting_link_delivery_failed",
                                    email_retryable=False)
        return "unavailable"


def link_mails(row):
    """The mails that carried this applicant's link, newest first."""
    from apps.integrations.models_email import EmailLog

    return EmailLog.objects.filter(source_kind=SOURCE_KIND, source_id=row.pk, event__in=LINK_EVENTS).order_by(
        "-created_at", "-pk",
    )


def latest_link_delivery(row):
    return link_mails(row).values_list("status", flat=True).first()


def schedule_verify(row, raw_token):
    row_id, to_email, link = row.pk, row.applicant_email, status_link(raw_token)
    # Generic on purpose: nothing the applicant typed is echoed to an unconfirmed address.
    with override_for():
        subject = gettext("Confirm your Space Works hosting request")
        body = gettext(
            "Someone asked to host a makerspace on Space Works using this email address.\n\n"
            "Confirm the request: {link}\n\n"
            "This link expires in 48 hours. After you confirm, the same link shows your "
            "request's status.\n\n"
            "If you didn't ask to host a makerspace on Space Works, ignore this email and "
            "nothing will happen."
        ).format(link=link)
    transaction.on_commit(lambda: _send(
        row_id, to_email=to_email, subject=subject,
        text_body=body, event="hosting_request_verify", audience="applicant",
    ))


def schedule_new(row):
    row_id = row.pk
    transaction.on_commit(lambda: _send_new(row_id))


def _send_new(row_id):
    try:
        path = reverse("admin:hosting_requests_hostingrequest_changelist")
        recipients = list(User.objects.filter(
            is_active=True, is_superuser=True, access_status=User.AccessStatus.ACTIVE,
        ).exclude(email="").only("email", "preferred_locale"))
    except Exception:
        logger.warning("hosting_request_new_failed", extra={"hosting_request_id": row_id})
        return
    for user in recipients:
        email = (user.email or "").strip()
        if email:
            with override_for(user=user):
                body = gettext(
                    "A new hosting request is waiting for review.\n\nReview it in the control plane: {path}"
                ).format(path=path)
                _send(row_id, to_email=email, subject=gettext("New hosting request"), text_body=body,
                      event="hosting_request_new", audience="superadmin", applicant=False)


def schedule_accepted(row):
    row_id, to_email, space = row.pk, row.applicant_email, row.space_name
    with override_for():
        subject = gettext("Your hosting request was accepted")
        body = gettext(
            "Your request to host the {noun} {space} on Space Works has been accepted.\n\n"
            "The platform team will set up your space and contact you."
        ).format(noun=_noun(row), space=space)
    transaction.on_commit(lambda: _send(
        row_id, to_email=to_email, subject=subject,
        text_body=body, event="hosting_request_accepted", audience="applicant",
    ))


def _noun(row):
    # Decision 295: requested_kind picks the noun for the applicant-facing sentences.
    return gettext("organization") if row.requested_kind == "organization" else gettext("makerspace")


def schedule_created(row, space):
    """Tell the requester their space exists; the two invitation emails carry the links."""
    from apps.makerspaces.space_kind import noun_label
    row_id, to_email, name = row.pk, row.applicant_email, space.name
    with override_for():
        subject = gettext("Your Space Works workspace is ready")
        body = gettext(
            "Your {noun} {name} is set up on Space Works.\n\n"
            "Two invitation emails follow: one to govern the organization and one to manage the "
            "space. Accept both while signed in to your own account (or create one with this "
            "email address)."
        ).format(noun=noun_label(space), name=name)
    transaction.on_commit(lambda: _send(
        row_id, to_email=to_email, subject=subject,
        text_body=body, event="hosting_request_created", audience="applicant",
    ))


def schedule_rejected(row):
    row_id, to_email, space, reason = (
        row.pk, row.applicant_email, row.space_name, row.rejection_reason,
    )
    with override_for():
        subject = gettext("Your hosting request was not accepted")
        body = gettext(
            "Your request to host the {noun} {space} on Space Works was not accepted.\n\nReason: {reason}"
        ).format(noun=_noun(row), space=space, reason=reason)
    transaction.on_commit(lambda: _send(
        row_id, to_email=to_email, subject=subject,
        text_body=body, event="hosting_request_rejected", audience="applicant",
    ))


def schedule_changes_requested(row, raw_token):
    row_id, to_email, space, note = row.pk, row.applicant_email, row.space_name, row.changes_note
    with override_for():
        subject = gettext("Changes requested on your hosting request")
        body = gettext(
            "The platform team asked for some changes to your request to host {space} on Space Works.\n\n"
            "What to change: {note}\n\nUpdate and resubmit your request: {link}\n"
        ).format(space=space, note=note, link=status_link(raw_token))
    transaction.on_commit(lambda: _send(
        row_id, to_email=to_email, subject=subject,
        text_body=body, event="hosting_request_changes_requested", audience="applicant",
    ))


def send_invitation(row, raw_token, inviter_name):
    """Send now (after the creating transaction committed) and report delivery status."""
    link = invite_link(raw_token)
    with override_for():
        lines = [
            gettext("{inviter_name} invited you to host your makerspace on Space Works.").format(
                inviter_name=inviter_name),
            "",
            gettext("Open the invitation: {link}").format(link=link),
            gettext("It expires on {expires_on}.").format(expires_on=clock_text("UTC", row.invite_expires_at)),
        ]
        if row.invite_note:
            lines += ["", gettext("Their note: {note}").format(note=row.invite_note)]
        lines += ["", gettext("If you weren't expecting this, you can ignore it.")]
        subject = gettext("{inviter_name} invited you to host your makerspace on Space Works").format(
            inviter_name=inviter_name)
        status = _send(
            row.pk, to_email=row.applicant_email, subject=subject,
            text_body="\n".join(lines), event="hosting_invitation", audience="applicant",
        )
    return link, status
