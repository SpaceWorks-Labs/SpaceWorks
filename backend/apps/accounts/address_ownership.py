"""Whose a record is that carries only an e-mail address, decided by proof and time (decisions 2287 and 2307).

An account owns what was made under an address while it had confirmed it, also after moving to another address. A
mailbox can pass from one person to the next, so every record goes to the FIRST account that gave the address up
after the record was made, and without one to the account that has it confirmed now. An address nobody confirmed (a
sign-up left open, a contact staff typed on a walk-in) proves nothing: it neither claims a record nor keeps one from
its owner.

The history is the audit log: ``auth.email_changed`` keeps a keyed fingerprint of the address given up, never the
address itself, and ``account.purged`` keeps the one of an erased account, so what was that person's never becomes the
next holder's. Fingerprints made with another SECRET_KEY match nothing, so such rows stay.
"""

from functools import cached_property

from apps.accounts.audit_events import fingerprint
from apps.accounts.services_registration_release import _normalize_email
from apps.makerspaces.secrets import decrypt_value

CHANGED, UNDONE, PURGED = "auth.email_changed", "auth.email_change_undone", "account.purged"
LEFT = CHANGED, PURGED


def confirmed_address(user):
    """The account's present address in sign-in form, or "" when its owner never confirmed it."""
    if not getattr(user, "email_verified_at", None):
        return ""
    sealed = getattr(user, "deletion_email_ciphertext", "")
    return _normalize_email((decrypt_value(sealed) if sealed else user.email) or "")


def _events(**filters):
    from apps.audit.models import AuditLog
    return AuditLog.objects.filter(target_type="accounts.user", **filters)


def _given_up(holders):
    """``(when, fingerprint, holder)`` for each address these accounts had confirmed and then left."""
    left = {holder: [] for holder in holders}
    events = _events(action__in=(*LEFT, UNDONE), target_id__in=holders).order_by("created_at", "pk")
    for when, action, holder, meta in events.values_list("created_at", "action", "target_id", "meta"):
        meta, rows = meta or {}, left[holder]
        if action == UNDONE:
            # Whatever the account went through after leaving this address was not the owner's doing.
            marks = [mark for _when, mark, _holder in rows]
            if meta.get("email_hash") in marks:
                del rows[len(marks) - marks[::-1].index(meta["email_hash"]):]
        elif meta.get("previous_email_hash") and (meta.get("via") != "control" or meta.get("previous_confirmed")):
            rows.append((when, meta["previous_email_hash"], holder))
    return [row for rows in left.values() for row in rows]


def accounts_that_left(marks):
    """Ids, as text, of the accounts that gave up an address with one of these fingerprints."""
    return set(_events(action__in=LEFT, meta__previous_email_hash__in=sorted(marks)).values_list("target_id", flat=True))


class OwnAddresses:
    """The addresses ``user`` proved. Nothing is read before the first question."""

    def __init__(self, user):
        self.user = user
        self.found = {}  # what address_records already read for this person

    @cached_property
    def current(self):
        return confirmed_address(self.user)

    @cached_property
    def _left(self):
        """fingerprint -> ``[(when, was it this person)]``, oldest first, over every account that left the address."""
        from apps.accounts.staff_identity import actor_ids_for
        mine = {str(pk) for pk in actor_ids_for(self.user)}
        own = _given_up(mine)
        marks = {mark for _when, mark, _holder in own} | ({fingerprint(self.current)} if self.current else set())
        if not marks:
            return {}
        others = accounts_that_left(marks) - mine
        result = {mark: [] for mark in marks}
        for when, mark, holder in sorted(own + _given_up(others)):
            if mark in marks:
                result[mark].append((when, holder in mine))
        return result

    def __bool__(self):
        return bool(self.current or self._left)

    def owns(self, address, when):
        """Whether a record made at ``when`` under ``address`` is this person's."""
        address = _normalize_email(address or "")
        if not address or not self:
            return False
        for left_at, mine in self._left.get(fingerprint(address), ()):
            if left_at > when:
                return mine
        return address == self.current
