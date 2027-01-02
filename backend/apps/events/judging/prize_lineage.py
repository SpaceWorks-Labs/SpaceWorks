"""Hack-money: a prize payment is bound to (prize, winning team), not to one award row.

A results correction creates NEW `EventAward` rows (append-only history). Keyed on the award row alone,
a prize that was already paid read as owed again on the corrected result and `record_payout` could pay
it twice. Every "was this paid / split / settled" check therefore asks about the award's LINEAGE: every
award of the event that names the same prize and the same team, across all result revisions.

A correction that drops a paid team from a prize cannot take the money back: it opens a recovery
(`recovery_opened`, the same row a post-payout disqualification opens) instead of silently re-opening
the amount. Nothing here moves money.
"""

from django.db.models import Exists, OuterRef, Q

from .models_payouts import HackathonPrizePayout
from .models_prize_money import HackathonPrizeOutcome
from .models_results import EventAward
from .provider_values import eligible_snapshot_ids


#: A repayment whose ledger receipt was voided did not happen (`prize_repayment_void`).
VOID_REPAYMENT = Q(kind="recovery_repaid", ledger_entry__voided_at__isnull=False)
#: Nor does the recovery that it closed count any more: `owes_back` decides anew, from the present.
CLOSED_BY_VOID = Q(resolution__kind="recovery_repaid", resolution__ledger_entry__voided_at__isnull=False)


def repaid_outcomes(**filters):
    return HackathonPrizeOutcome.objects.filter(~VOID_REPAYMENT, kind="recovery_repaid", **filters)


def _repaid():
    return Exists(repaid_outcomes(payout=OuterRef("pk")))


def _team(award):
    from apps.events.submissions.models_projects import SubmissionSnapshot
    return SubmissionSnapshot.objects.filter(pk=award.submission_snapshot_id).values_list(
        "submission__team_id", flat=True).get()


def lineage_ids(award):
    """This award's pk plus every other award of the same prize and team in the event, any revision."""
    ids = [award.pk]
    team = _team(award)
    others = EventAward.objects.filter(prize_id=award.prize_id, result__event_id=award.result.event_id,
        submission_snapshot__submission__team_id=team).exclude(pk=award.pk)
    return ids + list(others.values_list("pk", flat=True))


def result_awards(result):
    """The awards of one result revision as a correction starts from them: named, with what was already paid."""
    awards = list(result.awards.select_related("submission_snapshot__submission__event", "reason").order_by("prize_id", "rank", "pk"))
    paid = set(standing(HackathonPrizePayout.objects.filter(
        event_id=result.event_id, award__isnull=False)).values_list("prize_id", "award__submission_snapshot__submission__team_id"))
    winners = eligible_snapshot_ids([row.submission_snapshot for row in awards])
    return [{"prize_id": row.prize_id, "prize_name": row.prize_name, "snapshot_id": row.submission_snapshot_id,
             "title": row.submission_snapshot.project.get("title", ""), "rank": row.rank,
             "public_requested": row.public_requested, "tie_reason": row.reason.body if row.reason_id else "",
             "paid": (row.prize_id, row.submission_snapshot.submission.team_id) in paid,
             "eligible": row.submission_snapshot_id in winners} for row in awards]


def standing(payouts):
    """The payouts a winner still holds: not reversed, and not paid back after a recovery (decision 2336).

    Money that came back settles nothing, so the prize is owed again when the team may win again."""
    return payouts.filter(kind="payout", reversal__isnull=True).filter(~_repaid())


def standing_payouts(award):
    return standing(HackathonPrizePayout.objects.filter(award_id__in=lineage_ids(award)))


def replaced_by_new(award, recipient, *, shared):
    """The payout that a new one for this prize replaces: the last one that was paid back."""
    rows = HackathonPrizePayout.objects.filter(award_id__in=lineage_ids(award))
    return last_repaid(rows.filter(recipient_id=recipient) if shared else rows)


def last_repaid(payouts):
    return payouts.filter(kind="payout", reversal__isnull=True).filter(_repaid()).order_by("-pk").first()


def recovery_of(payout):
    """None, "open", "repaid", "waived" or "reinstated": how the payout's last recovery stands.

    Reinstating the team closes a recovery, and a later disqualification may open the next one; the last one
    counts. Money that was paid back stays paid back."""
    kinds = list(HackathonPrizeOutcome.objects.filter(~VOID_REPAYMENT, ~CLOSED_BY_VOID, payout=payout).order_by("pk").values_list("kind", flat=True))
    if "recovery_repaid" in kinds:
        return "repaid"
    state = None
    for kind in kinds:
        if kind == "recovery_opened":
            state = "open"
        elif state == "open" and kind in ("recovery_waived", "reinstated"):
            state = kind.removeprefix("recovery_")
    return state


def may_open_recovery(payout):
    """Staff who waived a recovery decided about this payout for good; reinstating the team only undid the reason."""
    return recovery_of(payout) in (None, "reinstated")


def awarded_now(event, payout):
    """The current published award of this prize to the paid team, or None."""
    from .prize_reads import current_awards
    return current_awards(event).filter(prize_id=payout.prize_id,
                                        submission_snapshot__submission__team_id=_team(payout.award)).first()


def won_now(event, payout):
    """The current award of the prize to the paid team, or its winning People's choice standing; None when it is
    somebody else's now. Whether the team is in the event at all is `entitled`."""
    if payout.award_id:
        return awarded_now(event, payout)
    standing_row = payout.peoples_choice_standing
    return standing_row if standing_row.winner else None


def entitled(event, payout):
    """Whether the paid team may have this prize now: it is theirs, and their project is eligible."""
    from .provider_values import snapshot_is_eligible
    source = won_now(event, payout)
    return source is not None and snapshot_is_eligible(event.pk, source.submission_snapshot_id)


def owes_back(event, payout):
    """The one rule for money to come back: the payout stands, net of valid repayments, and the team may not have it.

    It asks the present, never what was recorded on the way; staff who waived the money decided for good."""
    return (standing(HackathonPrizePayout.objects.filter(pk=payout.pk)).exists()
            and may_open_recovery(payout) and not entitled(event, payout))


def recoveries_for_correction_locked(*, event, actor, new_awards):
    """Inside the correcting transaction: a standing payout whose (prize, team) is no longer awarded opens a recovery,
    and one that the correction gives back to its team closes the recovery still open."""
    from .prize_outcomes import open_recovery_row
    from .prize_reclaim import close_recovery_row
    kept = {(award.prize_id, _team(award)) for award in new_awards}
    opened = []
    payouts = HackathonPrizePayout.objects.filter(event=event, kind="payout", reversal__isnull=True,
                                                  award__isnull=False).select_related("award__result")
    for payout in payouts.order_by("pk"):
        if (payout.prize_id, _team(payout.award)) in kept:
            if recovery_of(payout) == "open" and entitled(event, payout):
                close_recovery_row(event=event, payout=payout, actor=actor)
            continue
        if not may_open_recovery(payout):
            continue
        opened.append(open_recovery_row(event=event, payout=payout, actor=actor, note="Result corrected after payout",
                                        reason="result_corrected"))
    return opened
