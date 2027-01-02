"""Voiding the ledger receipt of a prize that was paid back (F78 of the release review).

The repayment was recorded by mistake, so the money never came back. A void receipt no longer counts as a repayment
(`prize_lineage.repaid_outcomes`): the payout stands again and the prize is not owed. The closed recovery cannot be
closed twice, so a new one is opened in the same transaction when the team may not have the prize now.
"""
from decimal import Decimal

from django.db.models import Sum
from django.utils.translation import gettext

from .boundary import mutation
from .errors import ProgrammeError
from .models_payouts import HackathonPrizePayout
from .models_prize_money import HackathonPrizeOutcome
from .prize_access import recorder_owner


def _require_room(payout):
    """The payout stands again after the void, so the prize must not have been paid to somebody since."""
    from .payout_split import lineage_shares
    from .prize_lineage import standing, standing_payouts
    if payout.award_id is None:
        paid_again = standing(HackathonPrizePayout.objects.filter(
            peoples_choice_standing_id=payout.peoples_choice_standing_id)).exists()
    else:
        held, shares = standing_payouts(payout.award), lineage_shares(payout.award)
        if not shares.exists():
            paid_again = held.exists()
        else:
            ceiling = payout.prize.amount_per_winner or shares.aggregate(total=Sum("amount"))["total"]
            paid = held.aggregate(total=Sum("amount"))["total"] or Decimal("0")
            paid_again = held.filter(recipient_id=payout.recipient_id).exists() or 0 < paid > ceiling - payout.amount
    if paid_again:
        raise ProgrammeError("prize_paid_again", gettext(
            "This prize was paid again after the money came back. Reverse the later payout first."))


def void_repayment(entry, actor, reason):
    from apps.payments.ledger_api import void
    from .payouts import require_recorder
    from .prize_lineage import owes_back
    from .prize_outcomes import open_recovery_row
    repaid = HackathonPrizeOutcome.objects.filter(ledger_entry=entry, kind="recovery_repaid").values(
        "event_id", "payout_id", "resolves_id").get()
    with mutation(repaid["event_id"], actor, owner=True,
                  gate=lambda event: recorder_owner(event, actor, outcome_id=repaid["resolves_id"]),
                  capability_command="judging.prize_outcomes.resolve_recovery",
                  capability_context={"data": {"reason": reason}}) as (event, _):
        require_recorder(actor, event)
        payout = HackathonPrizePayout.objects.select_for_update(of=("self",)).select_related(
            "award", "prize", "peoples_choice_standing").get(
            pk=repaid["payout_id"])
        _require_room(payout)
        entry = void(entry, actor, reason)
        if owes_back(event, payout):
            open_recovery_row(event=event, payout=payout, actor=actor, reason="repayment_voided",
                              note=gettext("The recorded repayment was voided"))
    return entry
