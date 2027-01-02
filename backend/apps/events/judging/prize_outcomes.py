"""Hack-money prize outcomes that are not payouts (append-only `HackathonPrizeOutcome` rows).

- G5 `fulfilled`: a non-cash prize (item, credit, perk) handed over or shipped. No ledger entry: if
  the space bought the item it recorded that purchase as an ordinary expense when it bought it.
- G8 `sponsor_paid`: a `sponsor_direct` prize the sponsor paid the winner itself. No expense.
- G4 `forfeited`: an unpaid prize after the claim window, by staff decision. No ledger effect at
  all, because no expense was ever recorded.
- G16 `recovery_opened` / `recovery_repaid` / `recovery_waived`: a winner disqualified AFTER a
  payout owes the money back. Opening never charges anyone; when staff record that it was repaid,
  a ledger RECEIPT (domain events, category prize_recovery) is written in the same transaction.
- `reinstated`: the team may win again, which closes an open recovery (`prize_reclaim`).

Who records: RECORD_PAYMENT holders or the Event Manager (C-38), behind `events.prize_payouts`.
"""

from django.utils.translation import gettext
from django.http import Http404
from django.utils import timezone

from apps.audit.services import record
from apps.makerspaces.local_time import to_local
from .boundary import command, mutation
from .prize_access import recorder_owner
from .errors import ProgrammeError
from .models_payouts import HackathonPrizePayout
from .models_prize_money import HackathonPrizeOutcome
from .serializers import validated
from .serializers_prize import ForfeitInput, FulfilInput, RecoveryResolveInput

SOURCE_KIND = "events.prize_recovery"


def _award(event, award_id):
    from .payouts import _published_award
    return _published_award(event, award_id)


def _row(event, award, kind, actor, **values):
    return HackathonPrizeOutcome.objects.create(makerspace=event.makerspace, event=event, award=award, kind=kind,
                                                recorded_by=actor, happened_on=values.pop("happened_on", None)
                                                or to_local(event.makerspace, timezone.now()).date(), **values)


def _settled(award):
    """An award is settled once paid (a standing payout), fulfilled, sponsor-paid or forfeited."""
    from .prize_lineage import lineage_ids, standing_payouts
    return standing_payouts(award).exists() or HackathonPrizeOutcome.objects.filter(
        award_id__in=lineage_ids(award), kind__in=("fulfilled", "sponsor_paid", "forfeited")).exists()


def fulfil(event_id, award_id, *, actor, data):
    """G5/G8: record a non-cash prize handed over or shipped, or a sponsor's direct payment."""
    from .payouts import require_recorder
    values = validated(FulfilInput, data)
    with mutation(event_id, actor, owner=True, gate=lambda event: recorder_owner(event, actor, award_id=award_id),
                  capability_command="judging.prize_outcomes.fulfil", capability_context={'data': data}) as (event, _):
        require_recorder(actor, event)

        def run():
            award = _award(event, award_id)
            prize = award.prize
            kind = "sponsor_paid" if prize.funding == "sponsor_direct" else "fulfilled"
            if kind == "fulfilled" and prize.kind == "cash":
                raise ProgrammeError("cash_prize", gettext("Record a cash prize the space pays as a payout."))
            if _settled(award):
                raise ProgrammeError("already_settled", gettext("This prize is already settled."))
            row = _row(event, award, kind, actor, method=values["method"], reference=values.get("reference", ""),
                       note=values.get("note", ""), happened_on=values["happened_on"])
            if kind == "sponsor_paid":  # Literal actions, so the audit catalogue labels each one.
                record(actor, "event.prize.sponsor_paid", makerspace=event.makerspace, target=row,
                       meta={"event_id": event.pk, "award_id": award.pk, "outcome_id": row.pk})
            else:
                record(actor, "event.prize.fulfilled", makerspace=event.makerspace, target=row,
                       meta={"event_id": event.pk, "award_id": award.pk, "outcome_id": row.pk})
                # Decision 628: the winner (the team leader, as for a forfeit) is told once, on this transition only.
                from .payouts import _leader
                from .ports import runtime
                from .prize_notices import prize_step_notice
                prize_step_notice(event, _leader(runtime().snapshot(award.submission_snapshot_id)),
                                  "prize_fulfilled", row.pk)
            return projection(row)
        return command(event, actor, values, path=f"prize-awards/{award_id}/fulfil", run=run)


def forfeit(event_id, award_id, *, actor, data):
    """G4: after the claim window, staff mark an unpaid prize (or one unpaid share) forfeited."""
    from .payout_split import lineage_shares
    from .prize_reclaim import claim_window
    from .prize_access import read_key
    from .prize_claims import clear_locked
    from .prize_access import event_for_money
    values = validated(ForfeitInput, data)
    def gate(event):
        from .prize_shares import require_claims
        recorder_owner(event, actor, award_id=award_id, share_id=values.get("share_id"))
        require_claims(event)
    event = event_for_money(actor, event_id)
    gate(event)
    from apps.events.services_capabilities import admit_capabilities
    admit_capabilities(event, "judging.prize_outcomes.forfeit", revalidate=gate, context={"data": data})
    with read_key(event.makerspace_id), mutation(event_id, actor, owner=True, gate=gate, capability_command="judging.prize_outcomes.forfeit", capability_context={'data': data}) as (event, _):
        def run():
            award = _award(event, award_id)
            share = None
            if values.get("share_id"):
                share = lineage_shares(award).select_for_update().filter(pk=values["share_id"]).first()
                if share is None:
                    raise Http404
            deadline = claim_window(event, award, share)
            if deadline is None or timezone.now() <= deadline:
                raise ProgrammeError("claim_window_open", gettext("A prize is forfeited only after its claim window closes."))
            if share is not None:
                from .prize_lineage import standing_payouts
                if share.state == "forfeited":
                    raise ProgrammeError("already_settled", gettext("This prize is already settled."))
                if standing_payouts(award).filter(recipient_id=share.member_id).exists():
                    raise ProgrammeError("already_settled", gettext("This share was paid."))
                share.state, share.version = "forfeited", share.version + 1
                share.save()
                clear_locked(share, pan=True)
            elif _settled(award):
                raise ProgrammeError("already_settled", gettext("This prize is already settled."))
            else:
                for unpaid in lineage_shares(award):
                    clear_locked(unpaid, pan=True)
            row = _row(event, award, "forfeited", actor, share=share, note=values["note"])
            record(actor, "event.prize.forfeited", makerspace=event.makerspace, target=row,
                   meta={"event_id": event.pk, "award_id": award.pk, "outcome_id": row.pk,
                         "share_id": share.pk if share else None})
            from .payouts import _leader
            from .ports import runtime
            from .prize_notices import prize_step_notice
            prize_step_notice(event, share.member_id if share else _leader(runtime().snapshot(award.submission_snapshot_id)),
                              "prize_forfeited", row.pk)
            return projection(row)
        return command(event, actor, values, path=f"prize-awards/{award_id}/forfeit", run=run)


def project_payouts(event, project):
    """Every payout made to this project's winning snapshots."""
    from django.db.models import Q
    from .models_results import EventAward
    from apps.events.models import SubmissionSnapshot
    snapshots = SubmissionSnapshot.objects.filter(submission_id=project.pk).values("pk")
    awards = EventAward.objects.filter(submission_snapshot_id__in=snapshots).values("pk")
    # A People's choice payout (#181) names its winning standing instead of an award; it is recovered too.
    return HackathonPrizePayout.objects.filter(
        Q(award_id__in=awards) | Q(peoples_choice_standing__submission_snapshot_id__in=snapshots),
        event=event, kind="payout").select_related("award")


def open_recoveries_locked(*, event, project, actor, reason="disqualified"):
    """G16, inside the disqualifying transaction: every standing payout to this project's winning
    snapshots opens one recovery (amount owed back). It never charges the member."""
    from .prize_lineage import may_open_recovery
    opened = []
    for payout in project_payouts(event, project).filter(reversal__isnull=True).order_by("pk"):
        if not may_open_recovery(payout):
            continue
        note = gettext("Withdrawn after payout") if reason == "withdrawn" else gettext("Disqualified after payout")
        opened.append(open_recovery_row(event=event, payout=payout, actor=actor, note=note, reason=reason))
    return opened


def open_recovery_row(*, event, payout, actor, note, reason):
    """One `recovery_opened` row for a standing payout, audited, and its recipient told."""
    row = _row(event, payout.award, "recovery_opened", actor, payout=payout, amount=payout.amount,
               currency=payout.currency, note=note)
    record(actor, "event.prize.recovery_opened", makerspace=event.makerspace, target=row,
           meta={"event_id": event.pk, "award_id": payout.award_id, "payout_id": payout.pk, "outcome_id": row.pk,
                 "reason": reason})
    from .prize_notices import prize_step_notice
    prize_step_notice(event, payout.recipient_id, "prize_recovery_opened", row.pk)
    return row


def resolve_recovery(event_id, outcome_id, *, actor, data):
    """G16: record that the money came back (a ledger receipt) or waive it, with a note."""
    from .payouts import require_recorder
    values = validated(RecoveryResolveInput, data)
    with mutation(event_id, actor, owner=True, gate=lambda event: recorder_owner(event, actor, outcome_id=outcome_id),
                  capability_command="judging.prize_outcomes.resolve_recovery", capability_context={'data': data}) as (event, _):
        require_recorder(actor, event)

        def run():
            opened = HackathonPrizeOutcome.objects.select_related(
                "award", "payout__peoples_choice_standing__result").filter(
                event=event, pk=outcome_id, kind="recovery_opened").first()
            if opened is None:
                raise Http404
            if HackathonPrizeOutcome.objects.filter(resolves=opened).exists():
                raise ProgrammeError("already_resolved", gettext("This recovery is already closed."))
            entry = None
            if values["outcome"] == "repaid":
                from apps.payments.ledger_api import record_receipt
                entry = record_receipt(event.makerspace, "events", None, opened.amount, opened.currency,
                                       values["method"], values.get("reference", ""), values.get("receipt_id"),
                                       SOURCE_KIND, f"outcome:{opened.pk}", actor, category="prize_recovery",
                                       description=f"Prize repaid: {_prize_name(opened)}"[:300],
                                       entry_date=values["happened_on"], event=event)
            kind = "recovery_repaid" if entry is not None else "recovery_waived"
            row = _row(event, opened.award, kind, actor, payout=opened.payout, resolves=opened, amount=opened.amount,
                       currency=opened.currency, method=values.get("method", ""), reference=values.get("reference", ""),
                       note=values.get("note", ""), happened_on=values["happened_on"], ledger_entry=entry)
            if entry is not None:  # Literal actions, so the audit catalogue labels each one.
                record(actor, "event.prize.recovery_repaid", makerspace=event.makerspace, target=row,
                       meta={"event_id": event.pk, "outcome_id": row.pk, "ledger_entry_id": entry.pk})
                from .prize_reclaim import tell_paid_again
                tell_paid_again(event, opened.payout, f"outcome:{row.pk}")
            else:
                record(actor, "event.prize.recovery_waived", makerspace=event.makerspace, target=row,
                       meta={"event_id": event.pk, "outcome_id": row.pk, "ledger_entry_id": None})
            return projection(row)
        return command(event, actor, values, path=f"prize-outcomes/{outcome_id}/resolve", run=run)


def _prize_name(outcome):
    if outcome.award_id:
        return outcome.award.prize_name
    return outcome.payout.peoples_choice_standing.result.prize_name


def projection(row):
    resolved = row.kind == "recovery_opened" and HackathonPrizeOutcome.objects.filter(resolves=row).exists()
    return {"id": row.pk, "event_id": row.event_id, "award_id": row.award_id, "share_id": row.share_id,
            "payout_id": row.payout_id, "resolves_id": row.resolves_id, "kind": row.kind, "method": row.method,
            "reference": row.reference, "amount": row.amount, "currency": row.currency, "happened_on": row.happened_on,
            "note": row.note, "ledger_entry_id": row.ledger_entry_id, "created_at": row.created_at,
            "allowed_actions": ["resolve"] if row.kind == "recovery_opened" and not resolved else []}


def _team_in(event, outcome, allowed):
    from .payout_split import lineage_shares
    from .ports import runtime
    if outcome.award is None:
        return False
    people = list(lineage_shares(outcome.award).values_list("member_id", flat=True)) or list(
        runtime().snapshot(outcome.award.submission_snapshot_id).member_ids)
    return bool(people) and all(person in allowed for person in people)


def listing(event, *, actor):
    """Each outcome with the prize it is about and whose share or payout it was."""
    from .people_names import with_people
    rows = HackathonPrizeOutcome.objects.filter(event=event).select_related(
        "award", "share", "payout__peoples_choice_standing__result").order_by("-pk")
    people = [{**projection(row), "prize_name": _prize_name(row),
               "member_id": row.share.member_id if row.share_id else row.payout.recipient_id if row.payout_id else None}
              for row in rows]
    from .prize_access import allowed_payees
    allowed = allowed_payees(actor, event.makerspace_id)
    if allowed is not None:  # decision 2237: a row with no one person follows the whole winning prize
        people = [value for value, row in zip(people, rows)
                  if (value["member_id"] in allowed if value["member_id"] else _team_in(event, row, allowed))]
    return with_people(people, actor=actor, event=event, fields={"member_id": "member_name"})
