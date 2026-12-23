"""Platform IP rule edits shared by /control/ and the web console (#190): one lock-out guard, one unblock.

A deny rule that covers the editor's own address, with no allow rule covering it, would
lock the superadmin out of every sign-in page the moment it is saved.
"""

from django.db import transaction
from django.utils.translation import gettext_lazy

from apps.accounts import ip_rules
from apps.accounts.login_security_contract import IP_ALLOW, IP_DENY
from apps.audit import services as audit

LOCKOUT_MESSAGE = ("This deny rule covers the address you are using now and would lock you out. "
                   "Add an allow rule for your own address first.")
ALLOW_LOCKOUT_MESSAGE = gettext_lazy("This allow rule is what lets the address you are using now past a deny "
                                     "rule. Removing it would lock you out.")


def would_lock_out(editor_address, cidr=None, action=None, *, replacing_cidr=None):
    """True when the rule set left by this edit refuses ``editor_address`` and today's does not.

    Pass ``cidr``/``action`` for the saved rule, ``replacing_cidr`` for the one it replaces;
    a deletion passes only ``replacing_cidr``.
    """
    if editor_address is None:
        return False

    def refused(rules):
        return bool(ip_rules.covering(editor_address, IP_DENY, rules)
                    and not ip_rules.covering(editor_address, IP_ALLOW, rules))

    current = list(ip_rules.active_rules())
    after = [rule for rule in current if rule[0] != replacing_cidr]
    if cidr and action:
        after.append((cidr, action, None))
    return refused(after) and not refused(current)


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
