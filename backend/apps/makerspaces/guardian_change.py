"""Who a minor's guardian is after an edit, and how a wrongly connected account leaves (decisions 2291, 2324).

A guardian's e-mail typed wrongly can connect a stranger's account to a child. So a new address is never saved
silently over a connected account: staff say whether it corrects the address or names another person. The same
answer decides about any changed name, e-mail or phone; without it the change is another person's. A
correction to an address that is not the account's disconnects the account and ends the consents IT signed; a
signature taken at the desk came from the guardian and stays. The connected person can also leave by themselves.
"""
import json
from unicodedata import decimal

from django.db import transaction
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, ValidationError

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace
from apps.makerspaces.community_policy import CommunityError
from apps.makerspaces.models import GuardianConsent, MinorProfile

CORRECTION, ANOTHER_PERSON = "correction", "another_person"
GUARDIAN_CHANGES = (CORRECTION, ANOTHER_PERSON)


class RecordChanged(CommunityError):
    """The record was saved after the caller read it. `profile` is the current one, for the 409 answer."""

    def __init__(self, profile, code="stale_minor_version", detail=None):
        super().__init__(code, detail or gettext(
            "Someone else changed this record, so nothing was saved. Check the current record and try again."), 409)
        self.profile = profile


class AlreadyRecorded(RecordChanged):
    """A new record was sent for somebody who has one, cleared or not (screens-07 r5 F1)."""

    def __init__(self, profile):
        super().__init__(profile, "minor_already_recorded", gettext(
            "This person is already recorded, so nothing was saved. Check the current record and change it there."))


_LOOK_UP = object()


def record_version(profile, consent=_LOOK_UP):
    """Names what a change is decided on: the record, the current consent and what the connected account is called.

    The save time alone misses what is written elsewhere: a signature or its end, an account merge, a changed name or
    address of the account, details erased with an account (screens-07 r7 F1). Keyed, because it holds private details.
    """
    from .minors import current_consent
    from .serializers_community import user_name
    consent, account = current_consent(profile) if consent is _LOOK_UP else consent, profile.guardian_user
    state = [profile.updated_at.isoformat(), consent.pk if consent else None, profile.date_of_birth, profile.declared_under_age,
             bool(profile.cleared_at), profile.guardian_name, profile.guardian_email, profile.guardian_phone,
             [account.pk, user_name(account), account.email] if account else None]
    return salted_hmac("makerspaces.minor_record_version.v1", json.dumps(state)).hexdigest()[:40]


def require_current(profile, version, only_new=False):
    """Refuse a change made on an older record (screens-07 r4 F1). The caller holds the row lock.

    `only_new`: the caller did not say that it changes a record, so it may not touch this one (r5 F1).
    """
    if only_new:
        raise AlreadyRecorded(profile)
    if version and version != record_version(profile):
        raise RecordChanged(profile)


def _folded(value):
    return (value or "").strip().casefold()


def _dialled(phone):
    """The digits of a number, so "+1 555-0100" and "001 5550100" are one phone, in whatever digits it was typed.

    The dialog reads them the same way (`features/community/staff/dialled.ts`); one list of spellings tests both."""
    digits = "".join(str(decimal(char)) for char in phone or "" if char.isdecimal())
    return digits[2:] if digits.startswith("00") else digits


def guardian_after_edit(profile, guardian_user=None, name=None, email=None, phone=None, change=None):
    """The (account, name, email, phone) a save leaves on `profile` (screens-07 F1, decision 2206).

    None is "not sent". Neither an unsent nor a blank value ever takes the guardian away: that is
    `remove_guardian`. A blank e-mail or phone clears that contact only when the same save also says who the
    guardian is, so somebody is always left on the record. A different account or `another_person` replaces the
    link and the old details; a different name without the answer `correction` takes the link away.
    """
    sent_name, sent_email, sent_phone = (name or "").strip(), (email or "").strip().lower(), (phone or "").strip()
    if change == ANOTHER_PERSON or (guardian_user is not None and guardian_user.pk != profile.guardian_user_id):
        return guardian_user, sent_name, sent_email, sent_phone  # the old name and contact were the previous guardian's
    named = bool(sent_name) or guardian_user is not None
    linked = profile.guardian_user
    if linked is not None and guardian_user is None and sent_name and change != CORRECTION:
        from .serializers_community import user_name
        known = {_folded(profile.guardian_name), _folded(user_name(linked))}
        linked = linked if _folded(sent_name) in known else None
    new_email = sent_email if sent_email or (named and email is not None) else profile.guardian_email
    if (linked is not None and new_email and _folded(new_email) != _folded(profile.guardian_email)
            and _folded(new_email) != _folded(linked.email)):
        if change != CORRECTION:
            raise ValidationError({"guardian_change": gettext(
                "Say whether the new e-mail corrects the guardian's address or belongs to another person.")})
        linked = None
    return (linked, sent_name or profile.guardian_name, new_email,
            sent_phone if sent_phone or (named and phone is not None) else profile.guardian_phone)


def signed_by(profile):
    """Who signed the consents on file, as they wrote their name: None without a current consent, blank when several differ.

    An expired signature that nobody revoked is compared too. That can only ask staff once more than needed.
    """
    from .minors import current_consent
    if current_consent(profile) is None:
        return None
    names = [row.signed_name.strip() for row in GuardianConsent.objects.filter(profile=profile, revoked_at__isnull=True)]
    return names[0] if len({_folded(name) for name in names}) == 1 else ""


def _changed(profile, guardian, signer):
    """Does a name, e-mail or phone say something new about who the guardian is? (decision 2324)

    The connected account's own name and address do not. The name of the only person who signed does not either while no
    name is recorded; over another name it does, as that person's e-mail and phone would stay (screens-07 r7 F2). An empty
    detail that is filled in does once somebody has signed: else a phone, then an e-mail, then a name would hand the
    consent to another person step by step (screens-07 r6 F1).
    """
    from .serializers_community import user_name
    account, name, email, phone = guardian
    linked, signed = profile.guardian_user, signer is not None
    on_record = _folded(profile.guardian_name) or _folded(user_name(linked) if linked else "")
    own_name, own_email = (_folded(user_name(account)), _folded(account.email)) if account is not None else ("", "")
    known = {on_record, own_name, _folded(signer) if linked is None and not on_record else ""}
    return bool(
        ((on_record or signed) and name and _folded(name) not in known)
        or ((profile.guardian_email or signed) and email and _folded(email) not in {_folded(profile.guardian_email), own_email})
        or ((profile.guardian_phone or signed) and phone and _dialled(phone) != _dialled(profile.guardian_phone)))


def same_guardian(profile, guardian, change=None, signer=None):
    """Is the guardian after this save the person on record, whose consents then stay? (decision 2324)

    Staff say so with `correction`; it covers every detail of the save. Without an answer a changed name, e-mail or
    phone is somebody else, and so is another account. `signer` is what `signed_by` says before the save.
    """
    account = guardian[0]
    if account is not None and account.pk != profile.guardian_user_id:
        return False
    if change == CORRECTION:
        return True
    return not ((account is None and profile.guardian_user_id is not None) or _changed(profile, guardian, signer))


def only_disconnects(profile, guardian, change):
    """Does a corrected address only take a wrong account off, with the guardian staying the same person?"""
    return change == CORRECTION and profile.guardian_user_id is not None and guardian[0] is None


def audit_correction(actor, profile, guardian):
    """Staff said a changed guardian is the same person: write down which details, never what they were."""
    def kinds(name, email, phone):
        return [kind for kind, value in (("name", name), ("email", email), ("phone", phone)) if value]
    _account, name, email, phone = guardian
    changed = kinds(_folded(name) != _folded(profile.guardian_name), _folded(email) != _folded(profile.guardian_email),
                    _dialled(phone) != _dialled(profile.guardian_phone))
    if changed:
        audit.record(actor, "membership.minor_guardian_corrected", makerspace=profile.makerspace, target=profile, meta={
            "changed": changed, "kinds_after": kinds(name, email, phone),
            "kinds_before": kinds(profile.guardian_name, profile.guardian_email, profile.guardian_phone)})


def disconnect(actor, profile, reason):
    """End the consents signed in the connected account and audit it. The caller holds the lock and clears the link.

    Only a connected guardian signs in an account, and another guardian ends every consent, so a live one is this
    person's even when it names an account that was merged into theirs since (screens-07 r4 F3).
    """
    from .guardian_link import connected_addresses
    from .minors import _revoke_live
    own = _folded(profile.guardian_email) == _folded(profile.guardian_user.email)  # the recorded address is this person's
    revoked = _revoke_live(actor, profile, reason, method=GuardianConsent.Method.GUARDIAN_ACCOUNT)
    audit.record(actor, "membership.minor_guardian_disconnected", makerspace=profile.makerspace, target=profile,
                 meta={"reason_code": reason, "consents_revoked": revoked, "own_address": own,
                       "address_digests": connected_addresses(profile)})
    return revoked


def leave(user, makerspace, profile_id):
    """"I'm not the guardian": the connected account leaves at once and staff are told."""
    from .minors import _write_gate
    from .notifications_guardian import notify_declined, tell_ended
    _write_gate(makerspace)
    with transaction.atomic():
        lock_makerspace(makerspace.pk, role="write", no_key=True)
        profile = MinorProfile.objects.select_for_update().filter(
            pk=profile_id, makerspace=makerspace, guardian_user=user, cleared_at__isnull=True).first()
        if profile is None:
            raise NotFound()
        ended = disconnect(user, profile, "not_the_guardian")
        profile.guardian_user = None
        profile.save(update_fields=["guardian_user", "updated_at"])
        notify_declined(profile)
        tell_ended(profile, None, ended)  # the member; the account that left knows
    return profile
