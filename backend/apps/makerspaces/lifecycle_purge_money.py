"""A purge deletes money rows, so it refuses while the space still owes or is owed money (decision 1132a).

Unsettled means: PENDING payments the space owns or routes, and open event payouts. Settle, cancel or void them
first. A migrated-out space is exempt: its money travelled in the dump and the source copy is a husk.
"""
from collections import defaultdict
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.utils.translation import gettext


def amounts_text(amounts):
    return "; ".join(f"{label}: " + ", ".join(f"{value} {cur.upper()}" for cur, value in sorted(by.items()))
                     for label, by in amounts.items() if by)


class PurgeRefusedUnsettledMoney(ValidationError):
    """Typed 409 `purge_refused_unsettled_money`; ``amounts`` names what is outstanding per currency."""

    status_code = 409
    code = "purge_refused_unsettled_money"

    def __init__(self, amounts):
        self.amounts = amounts
        super().__init__(gettext("Unsettled money blocks the purge (%(amounts)s). Settle or cancel it first.")
                         % {"amounts": amounts_text(amounts)}, code=self.code)


def unsettled_money(makerspace):
    from django.db.models import Q, Sum

    from apps.payments.event_payouts.obligation_models import EventPayoutObligation
    from apps.payments.models import Payment

    pending = Payment.objects.filter(status=Payment.Status.PENDING).filter(
        Q(makerspace=makerspace) | Q(via_makerspace=makerspace))
    owed = defaultdict(lambda: Decimal("0"))
    for row in pending.values("currency").annotate(total=Sum("amount")):
        owed[row["currency"]] += row["total"] or Decimal("0")
    payouts = defaultdict(int)
    for row in EventPayoutObligation.objects.filter(makerspace=makerspace, state="open", approved_minor__gt=0
                                                    ).values("currency").annotate(total=Sum("approved_minor")):
        payouts[row["currency"]] += row["total"]
    return {"pending_payments": {k: str(v) for k, v in owed.items()},
            "open_event_payouts_minor": dict(payouts)}


def require_money_settled(makerspace):
    from apps.tenant_migration.cutover import has_active_migrated_out_handoff

    if has_active_migrated_out_handoff(makerspace.pk):
        return
    amounts = unsettled_money(makerspace)
    if any(amounts.values()):
        raise PurgeRefusedUnsettledMoney(amounts)
