"""Which undo links of a changed address still work, and who is told (decisions 2263d and 2307).

An ``email_changed`` alert is the undo link of the address in ``previous_email``. Going back to that address
in any way counts as using its link: that link and every later alert end, or the owner of a mailbox the
account has left could move it again. A change made in ``/control/`` ends all of them.
"""

from django.db import transaction
from django.utils import timezone

from apps.accounts import audit_events, email_change_mail
from apps.accounts.staff_identity import is_person


def _open(user):
    from apps.accounts.models import SecurityAlert

    return SecurityAlert.objects.filter(user_id=user.pk, used_at__isnull=True)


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


def changed_in_control(request, user, before):
    """A superadmin changed ``user``'s address on its ``/control/`` page. ``before`` is the row as it was.

    Runs in the caller's transaction, after the save. Every alert still open went to the address the account
    no longer has, so all of them end, and so does every session except the superadmin's own browser.
    """
    from apps.accounts import device_memory, security_alerts
    from apps.accounts.credential_revocation import revoke_sessions_only

    own = user.pk == request.user.pk
    device = device_memory.lookup(request, user) if own else None
    revoke_sessions_only(user, reason="account.email_changed", actor=request.user)
    _open(user).update(used_at=timezone.now())
    audit_events.record_auth_event(request.user, "auth.email_changed", target=user, meta={
        "email_hash": audit_events.fingerprint(user.email),
        "previous_email_hash": audit_events.fingerprint(before.email), "via": "control",
        # The account's own proof of the old address: deletion still finds what was made under it (address_records).
        "previous_confirmed": bool(before.email_verified_at and not user.is_walk_in)})
    device_memory.restore(device)
    if own:
        request.session["credential_generation"] = user.credential_generation
    if not user.is_walk_in:  # the address on a walk-in is a contact staff typed, not an account's
        tell(user, before.email if before.email_verified_at else "", email_change_mail.CONTROL_OLD)
        tell(user, user.email, email_change_mail.CONTROL_NEW)
        security_alerts.email_moved(user)
