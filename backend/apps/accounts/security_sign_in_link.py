"""The one-time e-mailed sign-in link "This wasn't me" leaves behind (decision 2244).

Where password sign-in is off, unlinking the phone and providers could remove a member's
last way in, so another is given first: a link that signs them in once. It is an
``MFAChallenge`` row of its own purpose (never accepted by ``auth/mfa/*``), bound to the
credential state it was made in, and a second factor the person kept is still asked for.

The platform superadmin gets one only from the server (``superadmin_recovery``, decision 2289). That row
carries ``host``; a platform account and a link without it never go together.
"""

import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import gettext

from apps.accounts import audit_events, mfa_challenges, mfa_policy, mfa_sessions

logger = logging.getLogger(__name__)
PURPOSE = "sign_in_link"
TTL = timedelta(hours=24)
MAX_LINKS = 3  # per used alert: a lost mail never locks the owner out, and the mailbox is not flooded
MAX_ALL_LINKS = 10  # per used alert, whatever became of their mails
EVENT = "security_sign_in_link"
SOURCE = "accounts.sign_in_link"  # survives PII encryption, which stores a generic event name


def needed(user, found):
    """Whether removing what ``found`` lists leaves no way in, password sign-in being off."""
    from apps.accounts.models_login_methods import PlatformLoginMethods
    from apps.accounts.staff_identity import has_staff_role, is_person

    policy = PlatformLoginMethods.load()
    if policy.password_enabled or not is_person(user) or has_staff_role(user):
        return False  # the reset password is a way in
    return not (policy.passkeys_enabled and found["kept_passkeys"])


def create(user, alert_id=None, *, ttl=TTL, host=False):
    """A fresh link secret for a locked ``user``, made after their credentials have changed."""
    from apps.accounts.models_mfa import MFAChallenge, UserMFA
    from apps.accounts.password_reset_crypto import credential_fingerprint
    from apps.accounts.tokens import current_auth_generation

    row, _ = UserMFA.objects.get_or_create(user=user)
    raw = secrets.token_urlsafe(32)
    MFAChallenge.objects.create(
        user=user, token_digest=mfa_challenges.digest(raw), mfa_version=row.version,
        credential_fingerprint=credential_fingerprint(user, user.email),
        auth_generation=current_auth_generation(),
        context={"purpose": PURPOSE, "credential_generation": user.credential_generation, "alert": alert_id,
                 **({"host": True} if host else {})},
        expires_at=timezone.now() + ttl)
    return raw


def hold_for_reset(user):
    """An administrator's reset left no way in: the reset's own mail will carry a link (decision 2320).

    The secret made here is thrown away; the one that is mailed is made at delivery, so nobody,
    the administrator included, ever holds it."""
    from apps.accounts.models_mfa import MFAChallenge
    from apps.accounts.staff_identity import is_platform

    if not is_platform(user) and needed(user, {"kept_passkeys": False}):
        row = MFAChallenge.objects.get(token_digest=mfa_challenges.digest(create(user)))
        row.context = {**row.context, "reset": True}
        row.save(update_fields=["context"])


@transaction.atomic
def link_for_reset(user, alert_id):
    """The link the alert ``alert_id`` carries for a reset still waiting for one, else None.

    Only the reset's own alert (the first of its kind after the link) may carry it, and only in time."""
    from apps.accounts.models import SecurityAlert
    from apps.accounts.models_mfa import MFAChallenge

    link = MFAChallenge.objects.select_for_update().filter(
        user=user, context__purpose=PURPOSE, context__reset=True, consumed_at__isnull=True).order_by("-pk").first()
    if link is None or link.expires_at <= timezone.now() or not _unchanged(link, user):
        return None
    own = SecurityAlert.objects.filter(user=user, kind="mfa_changed", sent_at__gte=link.created_at)
    if own.order_by("pk").values_list("pk", flat=True).first() != alert_id:
        return None
    raw = secrets.token_urlsafe(32)
    link.token_digest, link.expires_at = mfa_challenges.digest(raw), timezone.now() + TTL
    link.save(update_fields=["token_digest", "expires_at"])
    return _url(raw)


def _url(raw):
    return f"{(settings.PUBLIC_APP_BASE_URL or '').rstrip('/')}/security/not-me#signin={raw}"


def send(user, raw, *, to=None):
    """True when the mail was accepted. The link is never persisted in the mail log.

    ``to`` is the earlier address its reader has just proved, for an account that has none now (decision 2307).
    Never for a platform account.
    """
    from apps.integrations.dispatch import dispatch_email
    from apps.integrations.transient_mail import accepted
    from config.locale_resolution import override_for

    context = {"user": user, "link": _url(raw),
               "hours": int(TTL.total_seconds() // 3600)}
    try:
        with override_for(user=user):
            subject = gettext("Your one-time Space Works sign-in link")
            text_body = render_to_string("email/security_sign_in_link.txt", context)
            html_body = render_to_string("email/security_sign_in_link.html", context)
        link = _by_secret(raw)
        log = dispatch_email(
            source_kind=SOURCE, source_id=getattr(link, "pk", None), to_email=to or user.email,
            subject=subject, text_body=text_body, html_body=html_body,
            makerspace=None, stream="account", event=EVENT, audience="user",
            connection="platform", persist_body=False, sync=True, recipient_id=user.pk)
        sent = accepted(log)
    except Exception:
        logger.exception("sign_in_link_send_failed")
        return False
    if sent:
        audit_events.record_auth_event(user, "auth.sign_in_link_sent", target=user)
    return sent


def _links(user, alert_id):
    from apps.accounts.models_mfa import MFAChallenge

    return MFAChallenge.objects.filter(
        user=user, context__purpose=PURPOSE, context__alert=alert_id).order_by("-pk")


def _unchanged(link, user):
    """Whether the account's credentials are still those the link was made for."""
    from apps.accounts.password_reset_crypto import credential_fingerprint
    from apps.accounts.tokens import current_auth_generation

    return (link.auth_generation == current_auth_generation()
            and link.context.get("credential_generation") == user.credential_generation
            and link.credential_fingerprint == credential_fingerprint(user, user.email))


def renewable(user, alert_id):
    """Whether another link may go out: the last one has signed nobody in yet and the cap is not reached.

    A link counts as used only when its sign-in completed: one that ended in a second-factor challenge
    that was never passed (closed, expired, wrong codes, a hold) can be followed by another."""
    links = list(_links(user, alert_id))
    latest = links[0] if links else None
    return (latest is not None and _unfinished(latest) and _unchanged(latest, user)
            and len(links) < MAX_ALL_LINKS and len(links) - len(_undelivered(links)) < MAX_LINKS)


def _undelivered(links):
    """Ids of the links whose mail certainly never left; an uncertain answer is not among them."""
    from apps.integrations.models import EmailLog

    rows = EmailLog.objects.filter(source_kind=SOURCE, source_id__in=[link.pk for link in links])
    return {pk for pk, status, metadata in rows.values_list("source_id", "status", "source_metadata")
            if _never_left(status, metadata)}


def _never_left(status, metadata):
    """A mail skipped on a retry may still have arrived with its first, unanswered try."""
    acceptance = metadata.get("acceptance")
    if status == "skipped":
        return acceptance != "unknown"
    return status in ("failed", "pending") and acceptance == "definite_nonacceptance"


def acceptance_after(metadata, refused):
    """What to record for this try: once a try may have arrived, a later refusal does not undo it."""
    if refused and metadata.get("acceptance") != "unknown":
        return "definite_nonacceptance"
    return "unknown"


def _by_secret(raw):
    from apps.accounts.models_mfa import MFAChallenge

    return MFAChallenge.objects.filter(token_digest=mfa_challenges.digest(raw)).first()


def register():
    from apps.integrations.delivery_sources import DeliverySource, register as register_source

    register_source(SOURCE, DeliverySource(_may_send, digestible=False))


def _may_send(log):
    """Only a copy still in memory or in its sealed task can go, and only while its link still works."""
    from apps.accounts.models_mfa import MFAChallenge

    return bool(log.text_body) and MFAChallenge.objects.filter(
        pk=log.source_id, consumed_at__isnull=True, expires_at__gt=timezone.now()).exists()


def _unfinished(link):
    return link.consumed_at is None or bool(link.context.get("challenged") and not link.context.get("completed"))


def completed(link_id):
    """The sign-in this link started has completed: nothing further goes out for it."""
    from apps.accounts.models_mfa import MFAChallenge

    link = MFAChallenge.objects.select_for_update().filter(pk=link_id).first()
    if link is not None:
        link.context = {**link.context, "completed": True}
        link.save(update_fields=["context"])


def replace(user, alert_id):
    """End the earlier links of this alert, and any challenge still open from one, and make a new one;
    the caller holds the ``User`` row."""
    from apps.accounts.models_mfa import MFAChallenge

    ids = [link.pk for link in _links(user, alert_id)]
    MFAChallenge.objects.filter(user=user, context__sign_in_link__in=ids, consumed_at__isnull=True).update(
        consumed_at=timezone.now())
    _links(user, alert_id).filter(consumed_at__isnull=True).update(consumed_at=timezone.now())
    return create(user, alert_id)


@transaction.atomic
def redeem(raw, request):
    """Spend the link: a session, or the second-factor challenge of a person who has one."""
    from apps.accounts.models import User
    from apps.accounts.models_mfa import MFAChallenge, UserMFA
    from apps.accounts.security_not_me import SecurityAlertUsed
    from apps.accounts.services_mfa import active
    from apps.accounts.staff_identity import is_platform
    from apps.accounts.surface_policy import token_kind

    found = MFAChallenge.objects.filter(
        token_digest=mfa_challenges.digest(raw), context__purpose=PURPOSE).values("pk", "user_id").first()
    if found is None:
        raise SecurityAlertUsed()
    # The shared order: User, then the credential row, then the challenge.
    user = User.objects.select_for_update().get(pk=found["user_id"])
    UserMFA.objects.select_for_update().filter(user=user).first()
    link = MFAChallenge.objects.select_for_update().get(pk=found["pk"])
    if link.consumed_at is not None or link.expires_at <= timezone.now() or not _unchanged(link, user):
        raise SecurityAlertUsed()
    platform = is_platform(user)
    if platform != bool(link.context.get("host")):
        raise SecurityAlertUsed()
    active(user)
    challenged = mfa_policy.needs_challenge(user)
    link.consumed_at = timezone.now()
    link.context = {**link.context, "challenged": challenged}
    link.save(update_fields=["consumed_at", "context"])
    audit_events.record_auth_event(user, "auth.sign_in_link_used", target=user)
    context = {**mfa_sessions.context(request, surface="platform" if platform else "member",
                                      login_method="email_link"),
               "kind": token_kind(user), "credential_generation": user.credential_generation,
               "sign_in_link": link.pk}
    if challenged:
        return mfa_challenges.start(user, context=context)
    result = mfa_sessions.issue_session(user, context, request)
    mfa_sessions.record_completed_sign_in(user, context, request, result)
    _stamp_proof(user, result["access"], request)
    return result


def _stamp_proof(user, access, request):
    """The mailbox was just proved, so linking a new way in needs no second confirmation."""
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.reauthentication import stamp

    try:
        with transaction.atomic():
            request.user, request.auth = user, AccessToken(access)
            stamp(request)
    except Exception:  # the sign-in stands; the person confirms again when they link
        logger.exception("sign_in_link_proof_failed")
