"""Staff send a walk-in a link to make their own account (decision 2136, persona-fx-borrowers F7).

A walk-in was named at the desk, so sign-up stays silent for their address (the account-enumeration contract).
Instead, staff of a space that holds the walk-in press "Send account link". The address the walk-in gave gets a
single-use link for 72 hours. Whoever opens it chooses a password, and ``transition_walk_in_to_account`` turns the
same person record into an account, so their loans, charges and history stay theirs. The link proves the
mailbox, so the address is kept and counts as confirmed.

The token is signed and names what it was made for: the newest audited sending, the address and the walk-in state.
A newer sending, another address and the transition itself each end it, so it works once. Nothing here tells
staff whether the address has an account anywhere: the answer is the same for every walk-in with an e-mail.
"""
import logging
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.http import Http404
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext
from rest_framework import serializers
from rest_framework.exceptions import APIException

from apps.core.lock_order import lock_makerspace
from apps.accounts.login_methods import password_login_enabled
from apps.accounts.models import User
from apps.accounts.staff_identity import account_q, is_person
from apps.accounts.transition_services import WalkInTransitionError, transition_walk_in_to_account
from apps.audit import services as audit

logger = logging.getLogger(__name__)
SALT = "accounts.walk_in_account_link.v1"
MAX_AGE = 72 * 3600
SENDS_PER_DAY = 5
SENT = "member.walk_in_account_link_sent"


class AccountLinkError(APIException):
    def __init__(self, code, detail, status_code):
        self.status_code = status_code
        super().__init__({"code": code, "detail": detail}, code=code)


def address_digest(value):
    return salted_hmac(SALT, (value or "").strip().casefold()).hexdigest()[:16]


def _last_sending(user):
    from apps.audit.models import AuditLog
    return AuditLog.objects.filter(action=SENT, target_id=str(user.pk)).order_by("-pk").values_list("pk", flat=True).first()


def state(user):
    """What a link stands for: the newest sending to this person, the address, and that they are still a walk-in."""
    return [_last_sending(user), address_digest(user.email), bool(user.is_walk_in)]


def make_token(user):
    return signing.dumps({"u": user.pk, "s": state(user)}, salt=SALT)


def link_for(makerspace, token):
    """The space's own address when it has a verified one; the fragment keeps the token out of logs and Referer."""
    base = (settings.PUBLIC_APP_BASE_URL or "").rstrip("/")
    if makerspace.frontend_domain and makerspace.frontend_domain_status == makerspace.DomainStatus.VERIFIED:
        base = f"https://{makerspace.frontend_domain}"
    return f"{base}/reset-password#account={token}"


def _walk_in_of(makerspace, user_id, actor, action):
    """The person, when this space holds them and the actor's unit or group scope reaches them; 404 otherwise.

    A walk-in added while guest passes are on holds a pass and no membership. A guest is in no unit, so only staff
    of the whole space reach one, and only a pass staff may know of (decision 2335).
    """
    from apps.makerspaces.guest_pass_invites import known_to_staff
    from apps.makerspaces.member_unit_scope import is_narrowed, member_in_scope
    from apps.makerspaces.models import GuestPass, MakerspaceMembership
    membership = MakerspaceMembership.objects.filter(makerspace=makerspace, user_id=user_id).first()
    if membership is not None and member_in_scope(actor, membership, action):
        return membership.user_id
    if not is_narrowed(actor, makerspace.pk, action) and known_to_staff(
            GuestPass.objects.filter(makerspace=makerspace, holder_id=user_id)).exists():
        return user_id
    raise Http404()


def send(actor, makerspace, user_id, action):
    """Count and audit one sending, then mail it. Returns (walk-in, whether the mail went out)."""
    from apps.audit.models import AuditLog
    if not password_login_enabled():
        raise AccountLinkError("account_link_password_off", gettext(
            "Password sign-in is turned off here, so an account link would not work."), 409)
    with transaction.atomic():
        # The space before the person: the audit entry below refers to it, and membership writers lock it first.
        lock_makerspace(makerspace.pk, role="write", no_key=True)
        user = User.objects.select_for_update().get(pk=_walk_in_of(makerspace, user_id, actor, action))
        if not user.is_active or not user.is_walk_in or not (user.email or "").strip():
            raise AccountLinkError("account_link_not_possible", gettext(
                "An account link goes only to a walk-in whose record is active and has an e-mail address. "
                "The platform administrator can change both."), 409)
        recent = AuditLog.objects.filter(action=SENT, target_id=str(user.pk),
                                         created_at__gt=timezone.now() - timedelta(days=1)).count()
        if recent >= SENDS_PER_DAY:
            raise AccountLinkError("account_link_limit", gettext(
                "The link was sent several times today. Check the e-mail address, or try again tomorrow."), 429)
        audit.record(actor, "member.walk_in_account_link_sent", makerspace=makerspace, target=user,
                     meta={"address_digest": address_digest(user.email)})
    return user, _mail(makerspace, user)


def _mail(makerspace, user):
    """True when the mail was sent or queued; never raises (the sending is counted either way)."""
    from apps.integrations.dispatch import dispatch_email
    from config.locale_resolution import override_for
    try:
        link = link_for(makerspace, make_token(user))
        with override_for(None, makerspace):
            subject = gettext("Your account at %(space)s") % {"space": makerspace.name}
            text = gettext(
                "%(space)s lent you equipment at the desk. You can now make your own account with this e-mail "
                "address and see your loans online.\nChoose a password here:\n%(link)s\n"
                "The link works once and for 72 hours. If you did not borrow at %(space)s, ignore this message."
            ) % {"space": makerspace.name, "link": link}
        log = dispatch_email(to_email=user.email, subject=subject, text_body=text, makerspace=makerspace,
                             stream="account", event="walk_in_account_link", audience="requester",
                             persist_body=False, sync=True)
        return getattr(log, "status", "") not in ("failed", "skipped")
    except Exception as exc:  # no exception text: provider failures can carry credentials
        logger.error("walk_in_account_link_email_failed", extra={"user_id": user.pk, "error_class": type(exc).__name__})
        return False


def _invalid():
    return serializers.ValidationError({"code": "account_link_invalid", "detail": gettext(
        "This link has been used or is no longer valid. Ask the space to send a new one.")})


def _address_taken():
    # Only the owner of this mailbox reads this: they hold the link that was mailed to it.
    return serializers.ValidationError({"code": "account_link_address_taken", "detail": gettext(
        "This e-mail address already has an account. Sign in with it. Your desk loans stay on the space's record; "
        "ask the desk about them.")})


def _has_account(address, besides):
    return User.objects.filter(account_q(), email__iexact=address).exclude(pk=besides).exists()


def redeem(token, new_password):
    """Set the password and make the walk-in an account. The link proves the address, so it is kept as confirmed.

    What the link stands for is read again in ``write``, under the row lock: a refusal there undoes the transition.
    """
    from apps.accounts.services_password_reset_confirmation import recovery_password_error, validate_recovery_password
    try:
        data = signing.loads(token, salt=SALT, max_age=MAX_AGE)
        user = User.objects.get(pk=int(data["u"]))
    except (signing.BadSignature, KeyError, TypeError, ValueError, User.DoesNotExist):
        raise _invalid() from None
    if not is_person(user) or not user.is_active or not user.is_walk_in or data.get("s") != state(user):
        raise _invalid()
    if not password_login_enabled():  # only staff may use a password now, and the step cannot be undone
        raise serializers.ValidationError({"code": "account_link_password_off", "detail": gettext(
            "Password sign-in is turned off here, so this link cannot make an account. Ask the desk about your loans.")})
    if _has_account(user.email, user.pk):
        raise _address_taken()
    try:
        validate_recovery_password(new_password, user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError(recovery_password_error(exc)) from None
    now = timezone.now()

    def write(locked):
        if not locked.email and _has_account(user.email, user.pk):  # the transition dropped a taken address
            raise _address_taken()
        if not locked.is_active or state(locked)[:2] != data["s"][:2]:
            raise _invalid()
        locked.set_password(new_password)
        locked.email_verified_at = now
        locked.must_change_password = False
        locked.save(update_fields=["password", "email_verified_at", "must_change_password"])

    try:
        return transition_walk_in_to_account(user, actor=None, credential_writer=write, address_proven=True)
    except WalkInTransitionError:
        raise _invalid() from None
    except IntegrityError as exc:
        if "uniq_person_email" not in str(exc):
            raise
        raise _address_taken() from None  # a sign-up with the address was saved in the same moment
