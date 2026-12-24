"""A single-use link that lets a guardian recorded only by e-mail sign online (screens-07 r2 F1).

Staff type a guardian's e-mail; nothing says whether an account exists under it, and staff are never told. The
address gets a link instead. Whoever opens it signs in, and the link connects THAT account as the guardian only
when its verified e-mail is the recorded one, so a forwarded link (to the minor, for example) is worth nothing.

The token is signed and names the exact saved state of the record (`updated_at`). Connecting the account saves
the record, and so does every later correction, removal or clearing by staff: each of them ends the link.
The link never signs a consent. The guardian still reads the text and signs it in their own account.
"""
import logging
from datetime import timedelta
from urllib.parse import quote

from django.core import signing
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace
from apps.makerspaces.community_policy import CommunityError, policy_for
from apps.makerspaces.models import MinorProfile

logger = logging.getLogger(__name__)
SALT = "makerspaces.guardian_link.v1"
MAX_AGE = 14 * 24 * 3600
RESENDS_PER_DAY = 5


def make_token(profile):
    return signing.dumps({"p": profile.pk, "v": profile.updated_at.isoformat()}, salt=SALT)


def _address(value):
    return (value or "").strip().casefold()


def _invalid():
    return CommunityError("guardian_link_invalid", gettext(
        "This link has been used or is no longer valid. Ask the space to send a new one."), 404)


def send_link(profile):
    """E-mail the link after a saved record. True when the mail was sent or queued; never raises.

    Nothing is sent when an account is already linked, a consent stands, or no e-mail is recorded.
    """
    from apps.integrations.dispatch_outbox import dispatch_email
    from apps.integrations.transient_mail import accepted
    from apps.makerspaces.minors import current_consent
    from apps.makerspaces.platform import member_area_url
    from config.locale_resolution import override_for

    if (profile.guardian_user_id is not None or not profile.guardian_email or profile.cleared_at is not None
            or current_consent(profile) is not None):
        return False
    space = profile.makerspace
    try:
        link = f"{member_area_url(space).rstrip('/')}#guardian={quote(make_token(profile))}"
        with override_for(None, space):
            subject = gettext("%(space)s needs your guardian consent") % {"space": space.name}
            text = gettext(
                "%(space)s has named you as a parent or guardian.\n"
                "Sign in or create your account with this e-mail address, then read and sign the consent here:\n"
                "%(link)s\nThe link works once and for 14 days. If you do not know this space, ignore this message."
            ) % {"space": space.name, "link": link}
        return accepted(dispatch_email(
            to_email=profile.guardian_email, subject=subject, text_body=text, makerspace=space, persist_body=False,
            sync=True, stream="membership", event="guardian_consent_requested", audience="requester"))
    except Exception as exc:  # the record is saved; staff are told that no link went out
        logger.error("guardian_link_email_failed", extra={"minor_profile_id": profile.pk, "error_class": type(exc).__name__})
        return False


def resend(actor, makerspace, profile_id, record_version=None):
    """Send a fresh link for the same guardian; every earlier link ends. Returns (profile, was it sent)."""
    from apps.audit.models import AuditLog
    from apps.makerspaces.guardian_change import require_current
    from apps.makerspaces.minors import _write_gate, current_consent

    _write_gate(makerspace)
    with transaction.atomic():
        lock_makerspace(makerspace.pk, role="write", no_key=True)
        profile = MinorProfile.objects.select_for_update().get(pk=profile_id, makerspace=makerspace)
        require_current(profile, record_version)
        if (profile.cleared_at is not None or profile.guardian_user_id is not None or not profile.guardian_email
                or current_consent(profile) is not None):
            raise CommunityError("guardian_link_not_needed", gettext(
                "There is no one to send a link to: the guardian is connected, has no e-mail, or the consent is on file."), 409)
        recent = AuditLog.objects.filter(makerspace=makerspace, action="membership.minor_guardian_link_resent", target_id=str(profile.pk),
                                         created_at__gt=timezone.now() - timedelta(days=1)).count()
        if recent >= RESENDS_PER_DAY:
            raise CommunityError("guardian_link_limit", gettext(
                "The link was sent several times today. Check the guardian's e-mail address, or try again tomorrow."), 429)
        profile.save(update_fields=["updated_at"])  # the token names the saved state, so this ends earlier links
        audit.record(actor, "membership.minor_guardian_link_resent", makerspace=makerspace, target=profile)
    return profile, send_link(profile)


def claim(user, makerspace, token):
    """Connect `user` as the guardian the link was sent to. Repeating a finished claim changes nothing."""
    from apps.makerspaces.minors import _write_gate, is_minor, profile_for

    try:
        data = signing.loads(token, salt=SALT, max_age=MAX_AGE)
        profile_id, version = data["p"], data["v"]
    except (signing.BadSignature, KeyError, TypeError):
        raise _invalid() from None
    _write_gate(makerspace)
    with transaction.atomic():
        lock_makerspace(makerspace.pk, role="write", no_key=True)
        profile = MinorProfile.objects.select_for_update().filter(
            pk=profile_id, makerspace=makerspace, cleared_at__isnull=True).first()
        if profile is None:
            raise _invalid()
        if profile.guardian_user_id == user.pk:
            return profile
        if profile.guardian_user_id is not None or profile.updated_at.isoformat() != version:
            raise _invalid()
        if not user.email_verified_at or not profile.guardian_email or _address(user.email) != _address(profile.guardian_email):
            raise CommunityError("guardian_link_other_email", gettext(
                "Sign in with the account whose verified e-mail address this link was sent to."))
        if user.pk == profile.user_id or is_minor(profile_for(makerspace, user), policy_for(makerspace)):
            raise CommunityError("guardian_is_minor", gettext("A person recorded as a minor here cannot be a guardian."))
        profile.guardian_user = user
        profile.save(update_fields=["guardian_user", "updated_at"])
        audit.record(user, "membership.minor_guardian_linked", makerspace=makerspace, target=profile)
    return profile
