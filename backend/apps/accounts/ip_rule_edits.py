"""Platform IP rule edits shared by /control/ and the web console (#190): one lock-out guard, one unblock.

A deny rule that covers the editor's own address, with no allow rule covering it, would
lock the superadmin out of every sign-in page the moment it is saved.
"""

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy

from apps.accounts import ip_rules
from apps.accounts.login_security_contract import IP_ALLOW, IP_DENY
from apps.audit import services as audit

LOCKOUT_MESSAGE = gettext_lazy("This deny rule covers the address you are using now and would lock you out. "
                               "Add an allow rule for your own address first.")
ALLOW_LOCKOUT_MESSAGE = gettext_lazy("This allow rule is what lets the address you are using now past a deny "
                                     "rule. Removing it, or letting it end, would lock you out.")


def _rows():
    """Every stored rule, locked when the caller is in a transaction, so two edits cannot pass together."""
    from apps.accounts.models import IPAccessRule

    rows = IPAccessRule.objects.order_by("pk")
    if transaction.get_connection().in_atomic_block:
        rows = rows.select_for_update()
    return list(rows.values_list("pk", "cidr", "action", "expires_at"))


def lockout_message(editor_address, *, removed=(), saved=None):
    """The refusal for an edit that would lock ``editor_address`` out, now or once a rule ends; else None.

    The one check every route and form uses. ``removed`` is the ids going away (all of them, for a
    delete of several; the edited rule's own id for a change) and ``saved`` the ``(cidr, action,
    expires_at)`` being written. Today's rules and the resulting ones are compared now and at each
    later expiry.
    """
    if editor_address is None:
        return None
    current = _rows()
    before = [row[1:] for row in current]
    after = [row[1:] for row in current if row[0] not in set(removed)] + ([saved] if saved else [])

    def refused(rules, at):
        live = [(cidr, action, None) for cidr, action, expires in rules if expires is None or expires > at]
        return bool(ip_rules.covering(editor_address, IP_DENY, live)
                    and not ip_rules.covering(editor_address, IP_ALLOW, live))

    now = timezone.now()
    moments = [now] + sorted({expires for _, _, expires in before + after if expires and expires > now})
    if not any(refused(after, at) and not refused(before, at) for at in moments):
        return None
    allow = (saved and saved[1] == IP_ALLOW) or any(row[0] in set(removed) and row[2] == IP_ALLOW for row in current)
    return ALLOW_LOCKOUT_MESSAGE if allow else LOCKOUT_MESSAGE


@transaction.atomic
def unblock(actor, rows):
    """Lift automatic blocks now; one ``auth.ip_unblocked`` row each. Returns the count."""
    from apps.accounts.models import IPAutoBlock

    ids = {row.pk for row in rows if row.pk is not None}
    locked = IPAutoBlock.objects.select_for_update().filter(pk__in=ids).order_by("pk")
    count = 0
    for row in locked:
        audit.record(actor, "auth.ip_unblocked", target=row, meta={"ip_key": row.ip_key})
        row.delete()
        count += 1
    return count
