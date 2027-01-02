"""L21b (C-38): prize payouts, recorded by hand. Nothing is ever paid automatically.

Who records: a holder of RECORD_PAYMENT in the space, or the Event Manager (MANAGE_EVENTS). Each
payout writes one L5 ledger expense (domain ``events``, category ``prize``) in the same transaction.
Rows are append-only; a mistake is corrected with a reversal row, which voids that ledger expense.
A winner of a PUBLISHED result is paid at most once while a payout stands. A payout whose money came back
is never reversed: paying that winner again is a new payout that names the one it replaces (decision 2336).
"""

from django.utils.translation import gettext
from django.http import Http404
from rest_framework.exceptions import ValidationError

from apps.accounts import rbac
from apps.audit.services import record
from .boundary import command, mutation
from .prize_access import recorder_owner
from .errors import ProgrammeError
from .models_payouts import HackathonPrizePayout
from .models_results import EventAward, ResultPublicationState
from .ports import runtime
from .serializers import validated
from .serializers_l21b import PayoutInput, PayoutReverseInput

SOURCE_KIND = "events.prize_payout"


def may_record(actor, makerspace_id):
    return (rbac.can(actor, rbac.Action.RECORD_PAYMENT, makerspace_id)
            or rbac.can(actor, rbac.Action.MANAGE_EVENTS, makerspace_id))


def require_recorder(actor, event):
    from .feature import PRIZE_PAYOUTS, require_capability
    from apps.events.services_preflight import fresh_actor
    live = fresh_actor(actor)
    if not may_record(live, event.makerspace_id):
        from apps.admin_api.permissions import deny_local  # 593(1): standing without money authority is 403, no standing 404
        deny_local(live, event.makerspace_id, before=lambda _id: require_capability(event, PRIZE_PAYOUTS))
    require_capability(event, PRIZE_PAYOUTS)


def _published_award(event, award_id):
    state = ResultPublicationState.objects.filter(event=event).select_related("current_announcement").first()
    if state is None or state.current_announcement_id is None:
        raise ProgrammeError("results_unpublished", gettext("Prizes are paid only for published results."))
    award = EventAward.objects.select_related("prize").filter(
        pk=award_id, result_id=state.current_announcement.result_id, result__event=event).first()
    if award is None:
        raise Http404
    return award


def record_payout(event_id, *, actor, data):
    values = validated(PayoutInput, data)
    from .prize_access import read_key
    from .prize_access import event_for_money
    event = event_for_money(actor, event_id)
    recorder_owner(event, actor, award_id=values["award_id"])
    from apps.events.services_capabilities import admit_capabilities
    admit_capabilities(event, "judging.payouts.record_payout",
        revalidate=lambda event: recorder_owner(event, actor, award_id=values["award_id"]), context={"data": data})
    with read_key(event.makerspace_id), mutation(event_id, actor, owner=True,
            gate=lambda event: recorder_owner(event, actor, award_id=values["award_id"]),
            capability_command="judging.payouts.record_payout", capability_context={'data': data}) as (event, _):
        require_recorder(actor, event)

        def run():
            award = _published_award(event, values["award_id"])
            _require_payable(award)
            snapshot = require_eligible_snapshot(event, award.submission_snapshot_id)
            recipient = values.get("recipient_id") or _leader(snapshot)
            if recipient not in snapshot.member_ids:
                raise ValidationError({"recipient_id": gettext("Pay a member of the winning team.")})
            if values["expected_version"] != 0:
                raise ProgrammeError("stale_version", gettext("A new payout uses expected_version 0."), current_version=0)
            from .payout_checks import require_verified_claim
            from .payout_split import lineage_shares, payout_amount
            from .prize_lineage import replaced_by_new
            from .prize_precision import require_precision
            require_verified_claim(event, award, recipient, actor)  # verified details, and a second person (C-38 unchanged)
            amount = payout_amount(award, recipient, values.get("amount"))
            require_precision("amount", amount, event.makerspace)
            from .prize_tax import proposed_tds
            tds = values["tds_amount"] if values.get("tds_amount") is not None else proposed_tds(event.makerspace, amount)
            require_precision("tds_amount", tds, event.makerspace)
            if tds >= amount:
                raise ValidationError({"tds_amount": gettext("Tax deducted must be less than the gross prize.")})
            from apps.payments.ledger_api import record_expense
            from .options import currency
            money = currency(event.makerspace)
            payout = HackathonPrizePayout(makerspace=event.makerspace, event=event, award=award, prize=award.prize,
                                          recipient_id=recipient, amount=amount, tds_amount=tds,
                                          net_amount=amount - tds, currency=money,
                                          method=values["method"], reference=values["reference"],
                                          paid_on=values["paid_on"], recorded_by=actor,
                                          replaces=replaced_by_new(award, recipient, shared=lineage_shares(award).exists()))
            # A LedgerConflict (409) rolls the whole payout back with the event transaction.
            payout.ledger_entry = record_expense(
                event.makerspace, "events", None, amount, money, values["method"], values["reference"],
                values.get("receipt_id"), SOURCE_KIND, f"award:{award.pk}:{_attempt(award)}", actor,
                category="prize", description=_description(award, tds, money), entry_date=values["paid_on"],
                event=event)
            payout.save()
            from .prize_claims import clear_locked
            for share in lineage_shares(award).filter(member_id=recipient):
                clear_locked(share)
            record(actor, "event.prize.payout_recorded", makerspace=event.makerspace, target=payout,
                   meta={"event_id": event.pk, "award_id": award.pk, "prize_id": award.prize_id,
                         "ledger_entry_id": payout.ledger_entry_id})
            from .payout_notices import payout_recorded_notice
            payout_recorded_notice(payout)
            return projection(payout)
        return command(event, actor, values, path="prize-payouts", run=run)


def require_eligible_snapshot(event, snapshot_id):
    from .provider_values import snapshot_is_eligible

    if not snapshot_is_eligible(event.pk, snapshot_id):
        raise ProgrammeError("project_ineligible", gettext("This project is no longer eligible for a payout."))
    snapshot = runtime().snapshot(snapshot_id)
    if snapshot.event_id != event.pk or not snapshot.eligible:
        raise ProgrammeError("project_ineligible", gettext("This project is no longer eligible for a payout."))
    return snapshot


def _require_payable(award):
    """Hack-money G5/G8: only a cash prize the space pays is a payout; the rest are fulfilled."""
    if award.prize.funding == "sponsor_direct":
        raise ProgrammeError("sponsor_direct", gettext("The sponsor pays this prize directly; record it as fulfilled."))
    if award.prize.kind != "cash":
        raise ProgrammeError("non_cash_prize", gettext("Record a non-cash prize as handed over or shipped."))
    from .models_prize_money import HackathonPrizeOutcome
    from .prize_lineage import lineage_ids
    if HackathonPrizeOutcome.objects.filter(award_id__in=lineage_ids(award), share__isnull=True,
                                            kind__in=("fulfilled", "sponsor_paid", "forfeited")).exists():
        raise ProgrammeError("already_settled", gettext("This prize is already settled."))


def _description(award, tds, currency):
    """The ledger records the GROSS prize; a deduction is a memo for staff who file it outside SpaceWorks."""
    memo = f" (gross; tax deducted {tds} {currency.upper()})" if tds else ""
    return f"Prize: {award.prize_name}{memo}"[:300]


def _leader(snapshot):
    from apps.events.models import HackathonTeam
    leader = HackathonTeam.objects.filter(pk=snapshot.team_id).values_list("leader_id", flat=True).first()
    return leader if leader in snapshot.member_ids else (snapshot.member_ids[0] if snapshot.member_ids else None)


def _attempt(award):
    """Each payout after a reversal is a new ledger source, so the reversed expense stays void."""
    return HackathonPrizePayout.objects.filter(award=award, kind="payout").count() + 1


def reverse_payout(event_id, payout_id, *, actor, data):
    values = validated(PayoutReverseInput, data)
    with mutation(event_id, actor, owner=True, gate=lambda event: recorder_owner(event, actor, payout_id=payout_id),
                  capability_command="judging.payouts.reverse_payout", capability_context={'data': data}) as (event, _):
        require_recorder(actor, event)

        def run():
            payout = HackathonPrizePayout.objects.select_for_update().filter(
                event=event, pk=payout_id, kind="payout").first()
            if payout is None:
                raise Http404
            if values["expected_version"] != 0:
                raise ProgrammeError("stale_version", gettext("Reversals use expected_version 0."), current_version=0)
            if HackathonPrizePayout.objects.filter(reverses=payout).exists():
                raise ProgrammeError("already_reversed", gettext("This payout is already reversed."))
            from .prize_lineage import recovery_of
            recovery = recovery_of(payout)
            if recovery == "repaid":  # voiding the expense too would count the returned money twice (decision 2336)
                raise ProgrammeError("recovery_repaid", gettext("This prize was paid back, so its payout can no longer be reversed."))
            if recovery == "open":
                raise ProgrammeError("recovery_open", gettext("Close the open recovery for this payout before reversing it."))
            from apps.payments.ledger_api import void
            if payout.ledger_entry.voided_at is None:  # already void: the money is out of the totals, the payout still stands
                void(payout.ledger_entry, actor, values["reason"])
            row = HackathonPrizePayout.objects.create(
                makerspace=event.makerspace, event=event, award=payout.award,
                peoples_choice_standing=payout.peoples_choice_standing, prize=payout.prize,
                recipient_id=payout.recipient_id, kind="reversal", reverses=payout, amount=payout.amount,
                tds_amount=payout.tds_amount, net_amount=payout.net_amount, currency=payout.currency,
                method=payout.method, reference=payout.reference, paid_on=payout.paid_on,
                ledger_entry=payout.ledger_entry, recorded_by=actor)
            record(actor, "event.prize.payout_reversed", makerspace=event.makerspace, target=row,
                   meta={"event_id": event.pk, "payout_id": payout.pk, "ledger_entry_id": payout.ledger_entry_id})
            from .prize_reclaim import tell_paid_again
            tell_paid_again(event, payout, f"reversal:{row.pk}")
            return projection(row)
        return command(event, actor, values, path=f"prize-payouts/{payout_id}/reverse", run=run)


def listing(event_id, *, actor):
    from apps.events import event_authority
    from apps.events.models import Event
    event = Event.objects.select_related("makerspace").filter(pk=event_id).first()
    if event is None:
        raise Http404
    from .feature import PRIZE_PAYOUTS, require_capability
    if not (event_authority.can(actor, event, "manage_hackathon") or may_record(actor, event.makerspace_id)):
        # 593: staff standing without the authority is 403, no standing stays 404; the programme/capability
        # gate still answers first for an actor with standing (448).
        from apps.admin_api.permissions import deny_local
        deny_local(actor, event.makerspace_id, before=lambda _space: (
            runtime().require_programme(event), require_capability(event, PRIZE_PAYOUTS)))
    runtime().require_programme(event)
    require_capability(event, PRIZE_PAYOUTS)

    def standing(fresh):
        from apps.events.services_preflight import fresh_actor
        live = fresh_actor(actor)
        if not (event_authority.can(live, fresh, "manage_hackathon") or may_record(live, fresh.makerspace_id)):
            raise Http404
        require_capability(fresh, PRIZE_PAYOUTS)
    from .prize_access import admit_finance_read, allowed_payees, unit_awards
    admit_finance_read(event, actor, standing)
    rows = HackathonPrizePayout.objects.filter(event=event).select_related(
        "award", "peoples_choice_standing__result", "replaces").order_by("-pk")
    allowed = allowed_payees(actor, event.makerspace_id)
    if allowed is not None:  # prize money stays in the unit, as recording it does (decision 2237)
        rows = rows.filter(recipient_id__in=allowed)
    recorder = may_record(actor, event.makerspace_id)
    from .people_names import with_people
    payouts = with_people([projection(row, recorder=recorder) for row in rows], actor=actor, event=event,
                          fields={"recipient_id": "recipient_name"})
    awards = unit_awards(payable_awards(event), actor, event.makerspace_id)
    with_people([share for award in awards for share in (*award["shares"], *award["members"])], actor=actor, event=event,
                fields={"member_id": "member_name"})
    return payouts, awards


def payable_awards(event):
    """The announced result's awards with their prize amount and whether a payout stands."""
    state = ResultPublicationState.objects.filter(event=event).select_related("current_announcement").first()
    if state is None or state.current_announcement_id is None:
        return []
    from .payout_split import award_extras
    from .prize_lineage import standing_payouts
    from .prize_reclaim import asked_again
    from .provider_values import snapshot_is_eligible
    again = asked_again(event)
    return [{"id": award.pk, "prize_name": award.prize_name, "rank": award.rank,
             "title": project.title, "members": [{"member_id": pk} for pk in project.member_ids],
             "amount_per_winner": award.prize.amount_per_winner, "paid": standing_payouts(award).exists(),
             **award_extras(award, again)}
            for award in EventAward.objects.select_related("prize").filter(
                result_id=state.current_announcement.result_id).order_by("prize_id", "rank")
            if snapshot_is_eligible(event.pk, award.submission_snapshot_id)
            for project in (runtime().snapshot(award.submission_snapshot_id),)]


def payout_state(row):
    """paid | reversed | recovery_open | repaid for a payout, `reversal` for the row that reversed one."""
    from .prize_lineage import recovery_of
    if row.kind != "payout":
        return "reversal"
    if HackathonPrizePayout.objects.filter(reverses=row).exists():
        return "reversed"
    return {"open": "recovery_open", "repaid": "repaid"}.get(recovery_of(row), "paid")


def projection(row, *, recorder=True):
    state = payout_state(row)
    # A People's choice payout (#181) names its winning standing instead of a judged award.
    name = row.award.prize_name if row.award_id else row.peoples_choice_standing.result.prize_name
    return {"id": row.pk, "event_id": row.event_id, "award_id": row.award_id, "prize_id": row.prize_id,
            "peoples_choice_standing_id": row.peoples_choice_standing_id,
            "prize_name": name, "recipient_id": row.recipient_id, "kind": row.kind,
            "reverses_id": row.reverses_id, "amount": row.amount, "tds_amount": row.tds_amount,
            "net_amount": row.net_amount if row.net_amount is not None else row.amount - row.tds_amount,
            "currency": row.currency, "method": row.method,
            "reference": row.reference, "paid_on": row.paid_on, "ledger_entry_id": row.ledger_entry_id,
            "created_at": row.created_at, "allowed_actions": ["reverse"] if recorder and state == "paid" else [],
            "state": state, "replaces_id": row.replaces_id,
            "replaces_paid_on": row.replaces.paid_on if row.replaces_id else None}
