"""Security alert emails with a single-use "this wasn't me" link (#62; lane S-B).

Kinds (``login_security_contract.ALERT_KINDS``): a sign-in from a new device, a password
change, a second-factor change, an account lockout (at most one an hour), a changed e-mail
address (sent to the OLD address, decision 2263d). Each is a
``SecurityAlert`` row plus platform mail (``makerspace=None``, stream ``account``, never
persisted, exempt from every opt-out). The emailed code of the unusual-login check is the
same kind of mail without a row or link.

The row is created with an unusable placeholder digest; only delivery mints the nonce,
writes its digest and puts the link in the mail, so the nonce never crosses the task
queue (the Celery argument is the alert id only). Labels (network, device) are cleared
once the mail is sent; an unsent alert keeps them until it expires
(``SECURITY_ALERT_LINK_TTL_DAYS``), and retention deletes the row 30 days after that.
"""

from django.utils.translation import gettext, gettext_noop
import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from apps.accounts.login_security_contract import (
    ALERT_EMAIL_CHANGED, ALERT_LOCKOUT, ALERT_MFA_CHANGED, ALERT_NEW_DEVICE, ALERT_PASSWORD_CHANGED,
)

logger = logging.getLogger(__name__)
TOKEN_SALT = "accounts.security_alert"
PLACEHOLDER = "p"  # a sha256 hex digest never starts with "p": the alert is not sent yet
LOCKOUT_EVERY = timedelta(hours=1)
SUBJECTS = {
    ALERT_NEW_DEVICE: gettext_noop("New sign-in to your Space Works account"),
    ALERT_PASSWORD_CHANGED: gettext_noop("Your Space Works password was changed"),
    ALERT_MFA_CHANGED: gettext_noop("How you sign in to your account changed"),
    ALERT_LOCKOUT: gettext_noop("Sign-in to your Space Works account was paused"),
    ALERT_EMAIL_CHANGED: gettext_noop("The e-mail address of your Space Works account was changed"),
}
EVENTS = {
    ALERT_NEW_DEVICE: "security_login_new_device", ALERT_PASSWORD_CHANGED: "security_password_changed",
    ALERT_MFA_CHANGED: "security_mfa_changed", ALERT_LOCKOUT: "security_account_locked",
    ALERT_EMAIL_CHANGED: "security_email_changed",
}
LOGIN_CODE_EVENT = "security_login_code"


def nonce_digest(nonce):
    return hashlib.sha256(nonce.encode()).hexdigest()


@transaction.atomic
def create(user, kind, *, network_label=None, ua_label=None, previous_email="", mail=True):
    """Queue one security fact; mailbox first, then other proven personal media (only those when ``mail`` is off)."""
    from apps.accounts.models import SecurityAlert
    if getattr(user, "pk", None) is None or user.is_tenant_dump_stub:
        return None
    now = timezone.now()
    row = SecurityAlert.objects.create(
        user_id=user.pk, kind=kind, nonce_digest=PLACEHOLDER + secrets.token_hex(31),
        network_label=(network_label or None) and network_label[:120], ua_label=(ua_label or None) and ua_label[:120],
        previous_email=previous_email, **({} if mail else {"used_at": now, "delivery_state": "skipped"}),
        sent_at=now, expires_at=now + timedelta(days=settings.SECURITY_ALERT_LINK_TTL_DAYS))
    pk = row.pk
    from apps.accounts import audit_events
    audit_events.record_auth_event(user, "auth.security_alert_queued", target=user, meta={"kind": kind})
    if mail:
        transaction.on_commit(lambda: enqueue(pk), robust=True)
    from apps.integrations.security_purpose import queue as queue_media
    try:
        with transaction.atomic():
            queue_media(user, row, alert=True)
    except Exception:
        logger.warning("security_alert_media_queue_failed", extra={"alert_id": pk})
    return row


def new_device(user, *, network_label=None, ua_label=None):
    return create(user, ALERT_NEW_DEVICE, network_label=network_label, ua_label=ua_label)


def password_changed(user):
    return create(user, ALERT_PASSWORD_CHANGED)


def email_changed(user, previous_email):
    """Told at the address the account had, which is the only one its owner is sure to read."""
    return create(user, ALERT_EMAIL_CHANGED, previous_email=previous_email)


def email_moved(user):
    """The address moved in a way whose mails go out as plain notices: only the other media are told."""
    return create(user, ALERT_EMAIL_CHANGED, mail=False)


@transaction.atomic
def account_locked(user, *, hold=False):
    """``hold`` (a second-factor hold starting) is never silenced by an earlier lockout alert."""
    from apps.accounts.models import SecurityAlert, User
    if not User.objects.select_for_update(no_key=True).filter(pk=user.pk).exists():
        return None
    if not hold and SecurityAlert.objects.filter(user_id=user.pk, kind=ALERT_LOCKOUT,
                                    sent_at__gte=timezone.now() - LOCKOUT_EVERY).exists():
        return None
    return create(user, ALERT_LOCKOUT)


def signin_method_linked(user):
    """A linked phone or provider is a new way in: the same "sign-in changed" alert."""
    return create(user, ALERT_MFA_CHANGED)


def on_mfa_changed(sender, user=None, change=None, **kwargs):
    if user is not None:
        create(user, ALERT_MFA_CHANGED)


def enqueue(alert_id):
    """Hand delivery to Celery when a worker exists; deliver inline otherwise."""
    from apps.integrations.mail_providers.outbox import enqueue_inline_allowed
    if enqueue_inline_allowed():
        try:
            from apps.accounts.tasks_security_alerts import deliver_security_alert_task
            deliver_security_alert_task.delay(alert_id)
            return
        except Exception:
            logger.warning("security_alert_enqueue_failed", exc_info=True)
    deliver(alert_id)


def link_for(row, nonce):
    token = signing.dumps({"a": row.pk, "n": nonce}, salt=TOKEN_SALT)
    base = (settings.PUBLIC_APP_BASE_URL or "").rstrip("/")
    return f"{base}/security/not-me#token={token}"


def deliver(alert_id):
    from .security_alert_delivery import deliver as send
    return send(alert_id)


def send_login_code(user_id, code):
    from apps.accounts.models import User
    from apps.integrations.dispatch import dispatch_email
    user = User.objects.filter(pk=user_id).first()
    if user is None or not (user.email or "").strip():
        return False
    minutes = max(1, settings.LOGIN_CODE_TTL_SECONDS // 60)
    base = (settings.PUBLIC_APP_BASE_URL or "").rstrip("/")
    context = {"user": user, "code": code, "minutes": minutes, "reset_link": f"{base}/reset-password"}
    from config.locale_resolution import override_for
    with override_for(user=user):
        subject = gettext("Your Space Works sign-in code")
        text_body = render_to_string("email/security_login_code.txt", context)
        html_body = render_to_string("email/security_login_code.html", context)
    log = dispatch_email(
        to_email=user.email, subject=subject, text_body=text_body, html_body=html_body,
        makerspace=None, stream="account", event=LOGIN_CODE_EVENT, audience="user",
        connection="platform", persist_body=False, sync=True, recipient_id=user.pk)
    from apps.integrations.transient_mail import accepted
    return accepted(log)
