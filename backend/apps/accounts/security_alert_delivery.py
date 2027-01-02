"""Durable, bounded security mail attempts; uncertain acceptance always requires reconciliation.

Only a digest survives an attempt. A retry mints a fresh nonce after explicit provider
nonacceptance; a crashed sending claim is reconciled against its redacted EmailLog.
"""
import secrets
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.utils import dateformat, timezone
from django.utils.translation import gettext
from django.template.loader import render_to_string

from . import audit_events
from .models_login_risk import SecurityAlert

MAX_ATTEMPTS = 4
SOURCE = "accounts.security_alert"
# Security notices without a link or code have no alert row: the mail log row is what is recovered.
NOTICE_SOURCE = "accounts.security_notice"


def _audit(row, state):
    audit_events.record_auth_event(row.user, "auth.security_alert_" + state, target=row.user,
        meta={"kind": row.kind, "attempt_id": str(row.attempt_id) if row.attempt_id else None})


def _finish(row, state):
    row.delivery_state = state
    row.delivery_retry_at = (timezone.now() + timedelta(minutes=2 ** row.delivery_attempts)
                             if state == "retry" else None)
    if state == "sent":
        row.network_label = row.ua_label = None
    row.save(update_fields=["delivery_state", "delivery_retry_at", "network_label", "ua_label"])
    _audit(row, "definite_failure" if state == "retry" else state)


def _outcome(log):
    if log is not None and log.status in {"sent", "delivered"}:
        return "sent"
    if log is not None and log.source_metadata.get("acceptance") == "definite_nonacceptance":
        return "retry"
    return "held"


def _never_left(log):
    """Its process stopped before the send: every sender marks the row before it calls the provider."""
    from apps.integrations.stale_pending import NOT_SENT_IN_TIME
    return log is not None and not log.attempts and (log.status == "pending" or log.error == NOT_SENT_IN_TIME)


def _log(row):
    from apps.integrations.models import EmailLog
    return EmailLog.objects.filter(source_kind=SOURCE, source_id=str(row.pk),
        source_metadata__attempt_id=str(row.attempt_id)).order_by("-pk").first()


def deliver(alert_id):
    from .security_alerts import EVENTS, SUBJECTS, link_for, nonce_digest
    from apps.integrations.dispatch import dispatch_email
    from config.locale_resolution import override_for
    from apps.integrations.notification_cutover import sending_allowed
    if not sending_allowed():
        return False
    with transaction.atomic():
        row = SecurityAlert.objects.select_for_update().select_related("user").filter(pk=alert_id).first()
        if row is None or row.delivery_state not in {"queued", "retry"}:
            return False
        if not row.previous_email and (not row.user.email or row.user.email_verified_at is None):
            _finish(row, "skipped")
            return False
        if row.used_at or row.expires_at <= timezone.now():
            _finish(row, "expired")
            return False
        if row.delivery_attempts >= MAX_ATTEMPTS:
            _finish(row, "held")
            return False
        if row.delivery_retry_at and row.delivery_retry_at > timezone.now():
            return False
        nonce = secrets.token_urlsafe(32)
        row.nonce_digest = nonce_digest(nonce)
        row.attempt_id, row.delivery_attempts = uuid4(), row.delivery_attempts + 1
        row.delivery_state, row.delivery_retry_at = "sending", timezone.now() + timedelta(minutes=15)
        row.save(update_fields=["nonce_digest", "attempt_id", "delivery_attempts", "delivery_state", "delivery_retry_at"])
        _audit(row, "attempt_queued")
    # Provider I/O must run outside the claim transaction, including the free profile.
    from . import security_sign_in_link
    reset_link = security_sign_in_link.link_for_reset(row.user, row.pk) if row.kind == "mfa_changed" else None
    from .security_not_me_links import browsers_stopped
    context = {"browsers_stopped": row.kind in ("password_changed", "mfa_changed") and browsers_stopped(row),
               "user": row.user, "alert": row, "link": link_for(row, nonce), "sign_in_link": reset_link,
               "expires_days": settings.SECURITY_ALERT_LINK_TTL_DAYS}
    started = False
    try:
        with override_for(user=row.user):
            subject = gettext(SUBJECTS[row.kind])
            text = render_to_string(f"email/security_{row.kind}.txt", context)
            html = render_to_string(f"email/security_{row.kind}.html", context)
        started = True
        log = dispatch_email(to_email=row.previous_email or row.user.email, subject=subject, text_body=text, html_body=html,
            makerspace=None, stream="account", event=EVENTS[row.kind], audience="user",
            connection="platform", persist_body=False, sync=True, recipient_id=row.user_id,
            source_kind=SOURCE, source_id=str(row.pk), source_metadata={"attempt_id": str(row.attempt_id)})
        state = _outcome(log)
    except Exception:
        # Rendering failed before transport, or an unknown dispatch failure. Never guess acceptance.
        state = _outcome(_log(row)) if started else "retry"
    with transaction.atomic():
        fresh = SecurityAlert.objects.select_for_update().filter(pk=row.pk).first()
        if fresh is None or fresh.attempt_id != row.attempt_id or fresh.delivery_state != "sending":
            return False
        _finish(fresh, state)
    if reset_link and state == "sent":
        audit_events.record_auth_event(row.user, "auth.sign_in_link_sent", target=row.user)
    return state == "sent"


def recover(limit=100):
    from django.db.models import Q
    from apps.operations.cloud_jobs import bounded, rotation
    from apps.operations.sweep_isolation import keep_going
    now = timezone.now()
    due = (SecurityAlert.objects.filter(delivery_state__in=("queued", "retry", "sending"))
           .filter(Q(delivery_retry_at__isnull=True) | Q(delivery_retry_at__lte=now)))
    # In turn, each on its own: an alert that fails on every run stays due and must not hold back the others.
    ids = rotation.take(due, "security-alerts", bounded.rows(limit))
    for pk in bounded.items(ids):
        with keep_going("accounts.security_alert_recovery", alert_id=str(pk)):
            with transaction.atomic():
                row = SecurityAlert.objects.select_for_update().filter(pk=pk).first()
                if row is None:
                    continue
                if row.delivery_state == "sending" and (row.delivery_retry_at is None or row.delivery_retry_at <= now):
                    log = _log(row)
                    _finish(row, "retry" if _never_left(log) else _outcome(log))
            deliver(pk)
    return len(ids)


def prepare(log):
    # Redacted logs never independently retry: only this module may mint a nonce.
    from django.db.models import Q
    to_the_person = (Q(previous_email="", user__email=log.to_email, user__email_verified_at__isnull=False)
                     | (Q(previous_email=log.to_email) & ~Q(previous_email="")))
    return bool(log.text_body and SecurityAlert.objects.filter(to_the_person, pk=log.source_id,
        attempt_id=log.source_metadata.get("attempt_id"), delivery_state="sending",
        user_id=log.recipient_id, user__is_tenant_dump_stub=False,
        expires_at__gt=timezone.now(), used_at__isnull=True).exists())


def notice_source(account_id, notice):
    """``dispatch_email`` arguments of a notice: the account it is about and which text it is, nothing more."""
    return {"source_kind": NOTICE_SOURCE, "source_id": str(account_id), "source_metadata": {"notice": notice}}


def _dated(parts, at):
    """A late text with no time of its own must not read as if it had just happened."""
    subject, text = parts
    when = gettext("When: %(sent_at)s") % {"sent_at": dateformat.format(timezone.localtime(at), "j M Y, H:i e")}
    return subject, f"{text}\n\n{when}", ""


def _notice_again(log):
    """(subject, text, HTML) of an interrupted notice, or None when it is no longer true."""
    from config.locale_resolution import override_for

    from . import account_merge_mail, email_change_mail as change, superadmin_recovery
    from .models import User

    from apps.integrations.stale_pending import LASTING_LIMIT

    if log.created_at < timezone.now() - LASTING_LIMIT:  # a retry by hand keeps the limit of the sweep
        return None
    user = User.objects.filter(pk=log.source_id, is_tenant_dump_stub=False).first()
    notice, address = log.source_metadata.get("notice"), (log.to_email or "").lower()
    if user is None or not address:
        return None
    if notice == "account_merged":
        with override_for(user=user):  # the text and its date in one language
            return _dated(account_merge_mail.linked_notice(), log.created_at)
    if notice == superadmin_recovery.NOTICE_EVENT:
        from apps.backup.operator_notice import superadmin_emails

        if address not in {email.lower() for email in superadmin_emails()}:
            return None
        with override_for():
            return _dated(superadmin_recovery.notice_text(user), log.created_at)
    if notice == change.DELETION:  # it points at the undo link mailed there, which must still be open
        from .email_change_undo import _links

        true = (user.deletion_requested_at is not None
                and _links(user, timezone.now()).filter(previous_email=log.to_email).exists())
    elif notice == change.DELETION_OWN:  # it says to restore by this address, so the account must still have it
        true = user.deletion_requested_at is not None and user.email.lower() == address
    elif notice == change.CONTROL_NEW:
        true = user.email.lower() == address
    else:  # this address no longer belongs to the account
        true = notice in change.NOTICES and user.email.lower() != address
    return change.rebuilt_notice(user, notice, log.created_at) if true else None


def prepare_notice(log):
    if log.text_body:  # the first send, written where it happened
        return True
    parts = _notice_again(log)
    if parts is None:
        return False
    from apps.integrations.delivery_content import render

    render(log, subject=parts[0], text_body=parts[1], html_body=parts[2])
    return True


def register():
    from apps.integrations.delivery_sources import DeliverySource, register as register_source
    register_source(SOURCE, DeliverySource(prepare, digestible=False))
    register_source(NOTICE_SOURCE, DeliverySource(prepare_notice, digestible=False))
    from .security_sign_in_link import register as register_sign_in_link
    register_sign_in_link()
