"""Which undo links of a changed address still work, and who is told (decisions 2263d and 2307).

An ``email_changed`` alert is the undo link of the address in ``previous_email``. Going back to that address
in any way counts as using its link: that link and every later alert end, or the owner of a mailbox the
account has left could move it again. A change made in ``/control/`` ends all of them; setting an address back
there does first what its undo link would have done.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.accounts import audit_events, email_change_mail
from apps.accounts.staff_identity import is_person


def _open(user):
    from apps.accounts.models import SecurityAlert

    return SecurityAlert.objects.filter(user_id=user.pk, used_at__isnull=True)


def _links(user, now):
    return _open(user).filter(expires_at__gt=now).exclude(previous_email="")


def recently_moved(user):
    """Whether the address changed so lately that its earlier owner may still undo it.

    The audit row covers an earlier address that was never confirmed and so has no link. A superadmin's change does
    not count: it ends every link.
    """
    from apps.audit.models import AuditLog

    now = timezone.now()
    if _links(user, now).exists():
        return True
    moves = AuditLog.objects.filter(
        action="auth.email_changed", target_type="accounts.user", target_id=str(user.pk),
        created_at__gt=now - timedelta(days=settings.SECURITY_ALERT_LINK_TTL_DAYS)).values_list("meta", flat=True)
    return any((meta or {}).get("via") != "control" for meta in moves)


def last_expiry(user, now):
    """When the last open alert ends, or ``None`` without one."""
    return _open(user).filter(expires_at__gt=now).order_by("-expires_at").values_list("expires_at", flat=True).first()


def discard_alerts(user, now):
    """An account is being deleted: only its expired alerts go.

    Whoever asked for the deletion may not be the owner, whose link still takes back what was added and has the
    restore mail sent. Retention and the final purge delete the others later.
    """
    from apps.accounts.models import SecurityAlert

    SecurityAlert.objects.filter(user_id=user.pk, expires_at__lte=now).delete()


def tell_of_deletion(user, now):
    """Every address that can still undo a change, and the account's own confirmed one."""
    for address in sorted(set(_links(user, now).values_list("previous_email", flat=True))):
        tell(user, address, email_change_mail.DELETION)
    if user.email_verified_at:
        tell(user, user.email, email_change_mail.DELETION_OWN)


def undo_link(alert, *, lock=False):
    """The undo link that using ``alert`` stands for: its own, or the first one made after it. ``None`` without one.

    An ordinary alert went to the address the account had then. If that address was changed later, the first
    undo link after the alert belongs to the same mailbox, so the address comes back before any link or reset
    code is sent. An alert made after the change was sent to the new address and brings nothing back. Platform
    accounts and merged records have no undo.
    """
    if not is_person(alert.user):
        return None
    if alert.previous_email:
        return alert
    rows = (_open(alert.user).filter(pk__gt=alert.pk, expires_at__gt=timezone.now())
            .exclude(previous_email="").order_by("pk"))
    return (rows.select_for_update(of=("self",)) if lock else rows).first()


def mailbox(user, alert):
    """Where a sign-in link of a used ``alert`` goes: the account's address, else the one that could not come back.

    Every alert ended by one use carries the same ``used_at``, so the undo link found is the one used with it.
    """
    from apps.accounts.models import SecurityAlert

    return user.email or (SecurityAlert.objects.filter(
        user_id=user.pk, pk__gte=alert.pk, used_at=alert.used_at).exclude(previous_email="")
        .order_by("pk").values_list("previous_email", flat=True).first() or "")


def returned_to(user, address, *, now):
    """End the undo link of ``address`` and every later alert of a locked account. True when there was one."""
    first = (_open(user).filter(previous_email=address, expires_at__gt=now).exclude(previous_email="")
             .order_by("pk").values_list("pk", flat=True).first())
    if first is None:
        return False
    _open(user).filter(pk__gte=first).update(used_at=now)
    return True


def tell(user, address, what):
    """Mail an address after the commit, without a link; ``what`` names the text (``email_change_mail``)."""
    if address:
        transaction.on_commit(lambda: email_change_mail.notice(user, address, what), robust=True)


def _link_of(user, address):
    """The open undo link that brings ``address`` back, or ``None``."""
    address = (address or "").strip().lower()
    return (_open(user).select_for_update(of=("self",)).filter(previous_email=address, expires_at__gt=timezone.now())
            .exclude(previous_email="").order_by("pk").first())


def _use_in_control(user, undo):
    """What using ``undo`` does besides moving the address, which the superadmin has just done."""
    from apps.accounts import security_sign_in_link
    from apps.accounts.security_not_me_methods import remove_added_methods, summary

    found = remove_added_methods(user, undo, undo=undo)
    user.set_unusable_password()
    user.save(update_fields=["password"])
    by_link = security_sign_in_link.needed(user, found)  # a reset password would be refused here
    if by_link:
        raw = security_sign_in_link.create(user, undo.pk)
        transaction.on_commit(lambda: security_sign_in_link.send(user, raw), robust=True)
    return {**summary(found), "sign_in_link": by_link}


def _tell_superadmin(request, removed):
    if removed is None:
        messages.warning(request, gettext(
            "Check this account's phone number, sign-in providers and two-step sign-in too: changing the address "
            "leaves them as they are."))
        return
    names = {"phone": gettext("the phone number"), "authenticator": gettext("a new authenticator app"),
             "passkeys": gettext("new passkeys"), "recovery_codes": gettext("the recovery codes"),
             "calendar_links": gettext("new calendar links"), "browser_alerts": gettext("browser notifications"),
             "staff_invitations": gettext("open staff invitations")}
    gone = [text for key, text in names.items() if removed[key]] + removed["providers"]
    text = gettext("This address was changed not long ago, so the change was undone completely. Removed: %(removed)s. "
                   "The old password no longer works.") % {"removed": ", ".join(gone) or gettext("nothing")}
    way_back = (gettext("We mailed the person a link that signs them in once.") if removed["sign_in_link"]
                else gettext("Ask the person to reset it on the sign-in page."))
    messages.warning(request, f"{text} {way_back}")


def changed_in_control(request, user, before):
    """A superadmin changed ``user``'s address on its ``/control/`` page. ``before`` is the row as it was.

    Runs in the caller's transaction, after the save. Every alert still open went to the address the account
    no longer has, so all of them end, and so does every session except the superadmin's own browser.
    """
    from apps.accounts import device_memory, security_alerts
    from apps.accounts.credential_revocation import revoke_all_credentials, revoke_sessions_only

    own = user.pk == request.user.pk
    undo = None if own else _link_of(user, user.email)
    device = device_memory.lookup(request, user) if own else None
    revoke = revoke_all_credentials if undo else revoke_sessions_only
    ended = revoke(user, reason="account.email_changed", actor=request.user)
    removed = {**_use_in_control(user, undo), "browser_alerts": ended["browser_alerts"]} if undo else None
    _open(user).update(used_at=timezone.now())
    audit_events.record_auth_event(request.user, "auth.email_changed", target=user, meta={
        "email_hash": audit_events.fingerprint(user.email),
        "previous_email_hash": audit_events.fingerprint(before.email), "via": "control",
        # The account's own proof of the old address: deletion still finds what was made under it (address_records).
        "previous_confirmed": bool(before.email_verified_at and not user.is_walk_in),
        **({"removed": removed} if undo else {})})
    device_memory.restore(device)
    if own:
        request.session["credential_generation"] = user.credential_generation
    if not user.is_walk_in:  # the address on a walk-in is a contact staff typed, not an account's
        proven = before.email_verified_at is not None
        tell(user, before.email, email_change_mail.CONTROL_OLD if proven else email_change_mail.UNPROVEN)
        tell(user, user.email, email_change_mail.CONTROL_NEW)
        security_alerts.email_moved(user)
        _tell_superadmin(request, removed)
