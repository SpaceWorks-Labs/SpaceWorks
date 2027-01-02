"""Paying a People's choice prize (#181 S3), by hand, exactly like a judged prize (L21b, C-38).

Only a PUBLISHED result that carries a prize can be paid, and only its winners (joint winners are
each paid once). The payout row, its L5 ledger expense, the reversal path and the winner's notice are
L21b's; the row names the winning standing instead of a judged award (the database requires exactly
one of the two). Nothing moves money automatically. The space's prize-tax proposal (#181 G7, record
only) applies as it does to a judged prize: the ledger expense is the gross, with tax deducted and net
stored on the row.
"""

from django.utils.translation import gettext
from django.http import Http404
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from . import payouts
from .boundary import command, mutation
from .prize_access import allowed_payees, recorder_owner, snapshot_payees
from .errors import ProgrammeError
from .models_payouts import HackathonPrizePayout
from .models_peoples_choice import PeoplesChoiceStanding
from .peoples_choice import require_live, result_for
from .peoples_choice_money import standing_paid as _standing_paid, tax_proposal
from .ports import runtime
from .prize_lineage import last_repaid
from .serializers import validated
from .serializers_l21b import PayoutRead
from .serializers_peoples_choice import PeoplesChoicePayoutInput


def payable(event_id, *, actor):
    from apps.events.models import Event
    event = Event.objects.select_related("makerspace").filter(pk=event_id).first()
    if event is None:
        raise Http404
    require_live(event)
    payouts.require_recorder(actor, event)
    # The rows below carry decrypted winning-team titles: read them under the live money-authority admission,
    # as payouts.listing does for the judged-prize list (R26-3).
    from .prize_access import admit_finance_read
    admit_finance_read(event, actor, lambda fresh: payouts.require_recorder(actor, fresh))
    result = result_for(event)
    if result is None or result.prize_id is None:
        return []
    from .provider_values import snapshot_is_eligible
    allowed = allowed_payees(actor, event.makerspace_id)  # as recording it: the whole team is in the unit
    return [{"id": row.pk, "prize_name": result.prize_name, "title": runtime().snapshot(row.submission_snapshot_id).title,
             "amount_per_winner": result.prize.amount_per_winner, "paid": _standing_paid(row),
             "tax_proposal": tax_proposal(event.makerspace)}
            for row in result.standings.filter(winner=True).order_by("pk")
            if snapshot_is_eligible(event.pk, row.submission_snapshot_id)
            and (allowed is None or allowed.issuperset(snapshot_payees(row.submission_snapshot_id)))]


def record_payout(event_id, *, actor, data):
    values = validated(PeoplesChoicePayoutInput, data)
    with mutation(event_id, actor, owner=True, gallery=True, gate=lambda event: recorder_owner(event, actor, standing_id=values["standing_id"]),
                  capability_command="judging.peoples_choice_payouts.record_payout", capability_context={'data': data}) as (event, _):
        require_live(event)
        payouts.require_recorder(actor, event)

        def run():
            standing = PeoplesChoiceStanding.objects.select_related("result__prize").filter(
                pk=values["standing_id"], result__event=event, winner=True).first()
            if standing is None:
                raise Http404
            prize = standing.result.prize
            if prize is None:
                raise ProgrammeError("no_prize", gettext("This People's choice award carries no prize to pay."))
            # As payouts._require_payable: only space-funded cash is a space expense (decision 296 review).
            if prize.funding == "sponsor_direct":
                raise ProgrammeError("sponsor_direct", gettext("The sponsor pays this prize directly; record it as fulfilled."))
            if prize.kind != "cash":
                raise ProgrammeError("non_cash_prize", gettext("Record a non-cash prize as handed over or shipped."))
            snapshot = payouts.require_eligible_snapshot(event, standing.submission_snapshot_id)
            recipient = values.get("recipient_id") or payouts._leader(snapshot)
            if recipient not in snapshot.member_ids:
                raise ValidationError({"recipient_id": gettext("Pay a member of the winning team.")})
            if _standing_paid(standing):
                raise ProgrammeError("payout_exists", gettext("This winner already has a recorded payout. Reverse it first."))
            if values["expected_version"] != 0:
                raise ProgrammeError("stale_version", gettext("A new payout uses expected_version 0."), current_version=0)
            amount = values.get("amount") or prize.amount_per_winner
            if not amount:
                raise ValidationError({"amount": gettext("This prize has no amount; enter what was paid.")})
            from .prize_tax import proposed_tds
            tds = values["tds_amount"] if values.get("tds_amount") is not None else proposed_tds(event.makerspace, amount)
            from .prize_precision import require_precision
            require_precision("amount", amount, event.makerspace)
            require_precision("tds_amount", tds, event.makerspace)
            if tds >= amount:
                raise ValidationError({"tds_amount": gettext("Tax deducted must be less than the gross prize.")})
            from apps.payments.ledger_api import record_expense
            from .options import currency
            money = currency(event.makerspace)
            attempt = HackathonPrizePayout.objects.filter(peoples_choice_standing=standing, kind="payout").count() + 1
            payout = HackathonPrizePayout(makerspace=event.makerspace, event=event, peoples_choice_standing=standing,
                                          prize=prize, recipient_id=recipient, amount=amount, tds_amount=tds,
                                          net_amount=amount - tds, currency=money, method=values["method"],
                                          reference=values["reference"], paid_on=values["paid_on"], recorded_by=actor,
                                          replaces=last_repaid(HackathonPrizePayout.objects.filter(
                                              peoples_choice_standing=standing)))
            memo = f" (gross; tax deducted {tds} {money.upper()})" if tds else ""
            payout.ledger_entry = record_expense(
                event.makerspace, "events", None, amount, money, values["method"], values["reference"],
                values.get("receipt_id"), payouts.SOURCE_KIND, f"peoples_choice:{standing.pk}:{attempt}", actor,
                category="prize", description=f"Prize: {standing.result.prize_name}{memo}"[:300],
                entry_date=values["paid_on"], event=event)
            payout.save()
            record(actor, "event.prize.payout_recorded", makerspace=event.makerspace, target=payout,
                   meta={"event_id": event.pk, "peoples_choice_standing_id": standing.pk, "prize_id": prize.pk,
                         "ledger_entry_id": payout.ledger_entry_id})
            from .payout_notices import payout_recorded_notice
            payout_recorded_notice(payout)
            return PayoutRead(payouts.projection(payout)).data
        return command(event, actor, values, path="peoples-choice/payouts", run=run)
