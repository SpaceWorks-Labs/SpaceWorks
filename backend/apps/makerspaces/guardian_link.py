"""A single-use link that lets a guardian recorded only by e-mail sign online (screens-07 r2 F1).

Staff type a guardian's e-mail; nothing says whether an account exists under it, and staff are never told. The
address gets a link instead. Whoever opens it signs in, and the link connects THAT account as the guardian only
when its verified e-mail is the recorded one, so a forwarded link (to the minor, for example) is worth nothing.

The token is signed and names the audited sending it belongs to and the address it went to. A newer sending, a
connected, disconnected or removed guardian, another address and clearing the record each end the link.
The link never signs a consent. The guardian still reads the text and signs it in their own account.
"""
import logging
from datetime import timedelta
from urllib.parse import quote

from django.core import signing
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace
from apps.makerspaces.community_policy import CommunityError, policy_for
from apps.makerspaces.models import MinorProfile

logger = logging.getLogger(__name__)
SALT = "makerspaces.guardian_link.v1"
MAX_AGE = 14 * 24 * 3600
SENDS_PER_DAY = 5  # the mail after a save and "send again" together (decision 2313)
SENDS = ("membership.minor_guardian_link_sent", "membership.minor_guardian_link_resent")
ASKED = "membership.minor_guardian_asked_again"  # a connected guardian, through a notice instead of a link
ASK_PAUSE = timedelta(minutes=2)
DISCONNECTED, LINKED = "membership.minor_guardian_disconnected", "membership.minor_guardian_linked"
ENDS_LINKS = (*SENDS, DISCONNECTED, LINKED, "membership.minor_guardian_removed")


def _state(profile):
    """What a link stands for: the newest audited sending or guardian change, and the recorded address."""
    from apps.audit.models import AuditLog
    last = AuditLog.objects.filter(makerspace=profile.makerspace, action__in=ENDS_LINKS, target_id=str(profile.pk)
                                   ).order_by("-pk").values_list("pk", flat=True).first()
    return [last, address_digest(profile.guardian_email)[:16]]


def make_token(profile):
    return signing.dumps({"p": profile.pk, "s": _state(profile)}, salt=SALT)


def address_key(value):
    return (value or "").strip().casefold()


def address_digest(value):
    """Names an address in the audit log without storing it. Another installation has another key, so there it matches nothing."""
    return salted_hmac(SALT, address_key(value)).hexdigest()


def _account_key(user_id):
    """Stands for an account next to the addresses: it may have none, or another one later (screens-07 r7 F3)."""
    return f"account:{user_id}"


def account_digests(user):
    """What a refusal is compared with for a connected account: the account itself and its address."""
    return {address_digest(key) for key in (_account_key(user.pk), user.email) if key}


def connected_addresses(profile):
    """Digests of what the connected account answers for: its own address, and those it or an account merged into it
    was connected through. Its address may have changed since, so the audited link decides (screens-07 r5 F3)."""
    from apps.accounts.staff_identity import actor_ids_for
    from apps.audit.models import AuditLog
    people = actor_ids_for(profile.guardian_user)
    rows = AuditLog.objects.filter(makerspace=profile.makerspace, action__in=(LINKED,), target_id=str(profile.pk)
                                   ).order_by("pk").values_list("actor_id", "meta")
    through = {meta.get("address_digest") for actor_id, meta in rows if actor_id in people} - {None}
    return sorted(through | ({address_digest(profile.guardian_user.email)} if profile.guardian_user.email else set()))


def _invalid():
    return CommunityError("guardian_link_invalid", gettext(
        "This link has been used or is no longer valid. Ask the space to send a new one."), 404)


def refused_addresses(makerspace, profiles):
    """{record id: digests of the addresses and accounts that said "I'm not the guardian" of it}. They are never asked again.

    The entry of that moment names them, whatever happened to the account since (screens-07 r5 F3). Older entries, and
    those of another installation, name none that match: then it is the present address of the account that said so, or of the
    one it was merged into, and the recorded address while it is still the one that was that account's when it left.
    """
    from apps.accounts.models import User
    from apps.audit.models import AuditLog
    wanted = {str(profile.pk): profile for profile in profiles}
    said, unchanged, named = {}, set(), {}
    rows = AuditLog.objects.filter(
        makerspace=makerspace, target_id__in=list(wanted),
        action__in=(DISCONNECTED, "membership.minor_recorded", "membership.minor_guardian_removed"),
    ).order_by("pk").values_list("target_id", "action", "actor_id", "meta") if wanted else ()
    for target, action, actor_id, meta in rows:
        if action == DISCONNECTED:
            if meta.get("reason_code") == "not_the_guardian":
                said.setdefault(target, set()).add(actor_id)
                named.setdefault(target, set()).update(meta.get("address_digests", ()))
                if meta.get("own_address"):
                    unchanged.add(target)
        elif action != "membership.minor_recorded" or meta.get("guardian_email_changed"):
            unchanged.discard(target)
    accounts, ask = {}, set().union(*said.values()) - {None}
    while ask:  # a merged account points at the one that carries on
        accounts.update({pk: (address_key(email), into) for pk, email, into in
                         User._base_manager.filter(pk__in=ask).values_list("pk", "email", "merged_into_id")})
        ask = {into for _email, into in accounts.values() if into} - set(accounts)
    refused = {}
    for target, people in said.items():
        addresses = set()
        for pk in people - {None}:
            addresses.add(_account_key(pk))
            while pk in accounts:
                email, pk = accounts[pk]
                addresses |= {email, _account_key(pk) if pk else ""}
        if target in unchanged:
            addresses.add(address_key(wanted[target].guardian_email))
        refused[wanted[target].pk] = named[target] | {address_digest(address) for address in addresses - {""}}
    return refused


def refuses(profile, email):
    return address_digest(email) in refused_addresses(profile.makerspace, [profile]).get(profile.pk, set())


def refuses_account(profile):
    return bool(account_digests(profile.guardian_user) & refused_addresses(profile.makerspace, [profile]).get(profile.pk, set()))


def _nobody_to_ask(profile):
    from apps.makerspaces.minors import current_consent
    return (profile.cleared_at is not None or profile.guardian_user_id is not None or not profile.guardian_email
            or current_consent(profile) is not None)


def _limit_reached(profile, asked=None):
    """Five mails a day for one record, and for one address (`asked`: or account) over all records of the space.

    An entry names the address it went to; where that does not match, a record counts by the address it has now.
    """
    from apps.audit.models import AuditLog
    own, address = str(profile.pk), address_key(asked or profile.guardian_email)
    digest = address_digest(address)
    sent = list(AuditLog.objects.filter(makerspace=profile.makerspace, action__in=(*SENDS, ASKED),
                                        created_at__gt=timezone.now() - timedelta(days=1)).values_list("target_id", "meta"))
    others = MinorProfile.objects.filter(makerspace=profile.makerspace, pk__in={int(target) for target, _meta in sent if target != own})
    same = {own, *(str(row.pk) for row in others if address_key(row.guardian_email) == address)}
    return sum(target in same or meta.get("address_digest") == digest for target, meta in sent) >= SENDS_PER_DAY


def due_after_save(actor, profile):
    """May the link go out for the new address just saved? Counts the sending; the caller holds the lock."""
    if _nobody_to_ask(profile) or refuses(profile, profile.guardian_email) or _limit_reached(profile):
        return False
    audit.record(actor, "membership.minor_guardian_link_sent", makerspace=profile.makerspace, target=profile,
                 meta={"address_digest": address_digest(profile.guardian_email)})
    return True


def send_link(profile):
    """E-mail the link of a counted sending. True when the mail was sent or queued; never raises.

    Nothing is sent when an account is already linked, a consent stands, or no e-mail is recorded.
    """
    from apps.integrations.dispatch_outbox import dispatch_email
    from apps.integrations.transient_mail import accepted
    from apps.makerspaces.platform import member_area_url
    from config.locale_resolution import override_for

    if _nobody_to_ask(profile):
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


def _ask_again(actor, profile):
    """Ask the connected guardian to sign again after their consent ended (screens-07 r6 F2). The caller holds the lock.

    One notice per two minutes, inside the same five a day; never to an account whose owner said "not me".
    """
    from apps.audit.models import AuditLog
    from apps.makerspaces.minors import active_terms, current_consent
    from apps.makerspaces.notifications_guardian import can_be_asked, notify_requested
    asked = profile.guardian_user.email or _account_key(profile.guardian_user_id)  # each account without one has its own limit
    if profile.cleared_at is not None or current_consent(profile) is not None:
        raise CommunityError("guardian_link_not_needed", gettext("There is nothing to ask: the consent is on file."), 409)
    if active_terms(profile.makerspace) is None:
        raise CommunityError("guardian_terms_missing", gettext("This space has not published guardian consent terms yet."), 409)
    if refuses_account(profile):
        raise CommunityError("guardian_link_refused", gettext(
            "This person said they are not the guardian. Enter another address, or take a signature at the desk."), 409)
    if AuditLog.objects.filter(makerspace=profile.makerspace, action__in=(ASKED,), target_id=str(profile.pk),
                               created_at__gt=timezone.now() - ASK_PAUSE).exists():
        raise CommunityError("guardian_asked_recently", gettext(
            "The guardian was asked a moment ago. Try again in two minutes."), 429)
    if not can_be_asked(profile):  # not counted: nothing goes out
        return False
    if _limit_reached(profile, asked):
        raise CommunityError("guardian_link_limit", gettext(
            "The guardian was asked several times today. Try again tomorrow, or take a signature at the desk."), 429)
    audit.record(actor, "membership.minor_guardian_asked_again", makerspace=profile.makerspace, target=profile,
                 meta={"address_digest": address_digest(asked)})
    result = notify_requested(profile)
    return result is not None and result.scheduled


def resend(actor, makerspace, profile_id, record_version=None):
    """Send a fresh link for the same guardian; every earlier link ends. A connected guardian gets a notice instead.

    Returns (profile, was it sent)."""
    from apps.makerspaces.guardian_change import require_current
    from apps.makerspaces.minors import _write_gate

    _write_gate(makerspace)
    with transaction.atomic():
        lock_makerspace(makerspace.pk, role="write", no_key=True)
        profile = MinorProfile.objects.select_for_update().get(pk=profile_id, makerspace=makerspace)
        require_current(profile, record_version)
        if profile.guardian_user_id is not None:
            return profile, _ask_again(actor, profile)
        if _nobody_to_ask(profile):
            raise CommunityError("guardian_link_not_needed", gettext(
                "There is no one to send a link to: the guardian is connected, has no e-mail, or the consent is on file."), 409)
        if refuses(profile, profile.guardian_email):
            raise CommunityError("guardian_link_refused", gettext(
                "This person said they are not the guardian. Enter another address, or take a signature at the desk."), 409)
        if _limit_reached(profile):
            raise CommunityError("guardian_link_limit", gettext(
                "The link was sent several times today. Check the guardian's e-mail address, or try again tomorrow."), 429)
        audit.record(actor, "membership.minor_guardian_link_resent", makerspace=makerspace, target=profile,
                     meta={"address_digest": address_digest(profile.guardian_email)})
    return profile, send_link(profile)


def names(token, makerspace_id):
    """Whether this is a link we signed for somebody recorded at this space, used up or too old included."""
    from apps.makerspaces.models import MinorProfile

    if not isinstance(token, str):
        return False
    try:
        profile_id = signing.loads(token, salt=SALT)["p"]
    except (signing.BadSignature, KeyError, TypeError):
        return False
    return MinorProfile.objects.filter(pk=profile_id, makerspace_id=makerspace_id).exists()


def claim(user, makerspace, token):
    """Connect `user` as the guardian the link was sent to. Repeating a finished claim changes nothing."""
    from apps.makerspaces.minors import _write_gate, is_minor, profile_for

    try:
        data = signing.loads(token, salt=SALT, max_age=MAX_AGE)
        profile_id, state = data["p"], data["s"]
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
        if profile.guardian_user_id is not None or _state(profile) != state:
            raise _invalid()
        if not user.email_verified_at or not profile.guardian_email or address_key(user.email) != address_key(profile.guardian_email):
            raise CommunityError("guardian_link_other_email", gettext(
                "Sign in with the account whose verified e-mail address this link was sent to."))
        if user.pk == profile.user_id or is_minor(profile_for(makerspace, user), policy_for(makerspace)):
            raise CommunityError("guardian_is_minor", gettext("A person recorded as a minor here cannot be a guardian."))
        profile.guardian_user = user
        profile.save(update_fields=["guardian_user", "updated_at"])
        audit.record(user, "membership.minor_guardian_linked", makerspace=makerspace, target=profile,
                     meta={"address_digest": address_digest(user.email)})
    return profile
