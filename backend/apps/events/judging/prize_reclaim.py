"""A winner who was paid once and must be paid again (decisions 2336 and 2354).

A payout can come undone: staff reverse it because the bank sent it back, or the winner paid it back after a
disqualification and the team was reinstated. The claim window is counted from the announcement, so by then it
has usually closed. The person gets a fresh window of the event's usual length instead, from the day their
money came back or, when that is later, from the day the team was reinstated.

One helper, `claim_window`, answers for the claim, "My prizes", the staff list and the forfeit. Somebody who was
never paid keeps the ordinary window; only a share made after the money came back shares the fresh one.
"""
from collections import defaultdict
from typing import NamedTuple

from django.utils.translation import gettext

from apps.audit.services import record
from .models_payouts import HackathonPrizePayout
from .models_prize_money import HackathonPrizeClaim, HackathonPrizeOutcome, HackathonPrizeShare

TEAM = "award__submission_snapshot__submission__team_id"


class Returned(NamedTuple):
    """One payout that did not stand: who had it, when it came back, and when the window starts again."""
    recipient_id: int | None
    since: object
    starts: object


def returned(payouts):
    """{(prize, team): [Returned]} for judged prizes, in two queries however many payouts there are."""
    rows = list(payouts.filter(award__isnull=False).values_list(
        "pk", "kind", "reverses_id", "prize_id", TEAM, "recipient_id", "created_at"))
    came, moments = {}, defaultdict(list)
    for _pk, kind, reverses_id, _prize, _team, _person, at in rows:
        if kind == "reversal":
            came[reverses_id] = at
    from .prize_lineage import VOID_REPAYMENT
    for payout_id, kind, at in HackathonPrizeOutcome.objects.filter(~VOID_REPAYMENT,
            payout_id__in=[row[0] for row in rows], kind__in=("recovery_repaid", "reinstated")).values_list(
            "payout_id", "kind", "created_at"):
        if kind == "recovery_repaid":
            came.setdefault(payout_id, at)
        moments[payout_id].append(at)
    groups = defaultdict(list)
    for pk, _kind, _reverses, prize_id, team_id, person, _at in rows:
        if pk in came:
            groups[(prize_id, team_id)].append(Returned(person, came[pk], max([came[pk], *moments[pk]])))
    return groups


def came_back(event, award):
    """The undone payouts of this prize and team; none while the team may not win."""
    from .prize_lineage import lineage_ids
    from .provider_values import snapshot_is_eligible
    if not snapshot_is_eligible(event.pk, award.submission_snapshot_id):
        return []
    groups = returned(HackathonPrizePayout.objects.filter(award_id__in=lineage_ids(award)))
    return [row for rows in groups.values() for row in rows]


def was_paid(rows, member_id):
    return any(row.recipient_id == member_id for row in rows)


def _due(event, base, rows, share):
    """`base` is the ordinary deadline. No share means the whole prize: anybody's fresh window counts."""
    from .options import option
    from apps.makerspaces.local_time import add_local_days
    starts = [row.starts for row in rows if share is None or row.recipient_id == share.member_id
              or row.since <= share.created_at]
    if base is None or not starts:
        return base
    return max(base, add_local_days(event.makerspace, max(starts), option(event, "prize_claim_days")))


def claim_window(event, award, share=None, *, rows=None):
    """Until when this share (or the whole prize) can be claimed; None without a deadline."""
    from . import prize_claims
    return _due(event, prize_claims.claim_deadline(event), came_back(event, award) if rows is None else rows, share)


def share_windows(event):
    """{share id: (paid before and now owed again, claim deadline)} for the staff lists, in a fixed number of queries."""
    from . import prize_claims
    from .prize_lineage import standing
    from .prize_reads import current_awards
    from .provider_values import eligible_snapshot_ids
    payouts = HackathonPrizePayout.objects.filter(event=event)
    groups, base = returned(payouts), prize_claims.claim_deadline(event)
    awards = list(current_awards(event).select_related("submission_snapshot__submission"))
    able = eligible_snapshot_ids([award.submission_snapshot for award in awards])
    live = {(award.prize_id, award.submission_snapshot.submission.team_id) for award in awards
            if award.submission_snapshot_id in able}
    held = set(standing(payouts.filter(award__isnull=False)).values_list("prize_id", TEAM, "recipient_id"))
    answer = {}
    for share in HackathonPrizeShare.objects.filter(event=event).select_related("award__submission_snapshot__submission"):
        key = (share.award.prize_id, share.award.submission_snapshot.submission.team_id)
        rows = groups.get(key, []) if key in live else []
        again = (share.state == "confirmed" and was_paid(rows, share.member_id)
                 and (*key, share.member_id) not in held)
        answer[share.pk] = (again, _due(event, base, rows, share))
    return answer


def asked_again(event):
    """Shares whose member was paid before and must give payee details again before staff can pay."""
    from .payout_checks import claims_flow
    if not claims_flow(event):
        return frozenset()
    given = set(HackathonPrizeClaim.objects.filter(event=event, submitted_at__isnull=False,
                                                   cleared_at__isnull=True).values_list("share_id", flat=True))
    return {pk for pk, (again, _deadline) in share_windows(event).items() if again and pk not in given}


def tell_paid_again(event, payout, ref, *, reinstated=False):
    """Tell the winner once that they can be paid again, while the prize is still theirs to win."""
    from .payout_checks import claims_flow
    from .prize_lineage import awarded_now
    from .prize_notices import prize_step_notice
    from .provider_values import snapshot_is_eligible
    if payout.award_id is None or not claims_flow(event):
        return
    award = awarded_now(event, payout)
    if award is None or not (reinstated or snapshot_is_eligible(event.pk, award.submission_snapshot_id)):
        return
    prize_step_notice(event, payout.recipient_id, "prize_claim_reopened", ref)


def _reinstated_row(*, event, payout, actor, resolves):
    from .prize_outcomes import _row
    row = _row(event, payout.award, "reinstated", actor, payout=payout, resolves=resolves, amount=payout.amount,
               currency=payout.currency, note=gettext("Team reinstated"))
    record(actor, "event.prize.reinstated", makerspace=event.makerspace, target=row,
           meta={"event_id": event.pk, "award_id": payout.award_id, "payout_id": payout.pk, "outcome_id": row.pk})
    return row


def close_recovery_row(*, event, payout, actor):
    """The money is the team's again: the open recovery closes and the winner is told."""
    from .prize_notices import prize_step_notice
    opened = HackathonPrizeOutcome.objects.filter(payout=payout, kind="recovery_opened").order_by("-pk").first()
    row = _reinstated_row(event=event, payout=payout, actor=actor, resolves=opened)
    prize_step_notice(event, payout.recipient_id, "prize_recovery_closed", row.pk)


def on_team_reinstated_locked(*, event, project, actor):
    """Inside the reinstating transaction. Money the winner still owed back is theirs again, so that recovery
    closes, unless a correction gave the prize to another team since. The project counts as eligible only after this
    step, so it asks `won_now` and not `entitled`. A winner whose money came back is owed it again, so their claim window starts again."""
    from .prize_lineage import recovery_of, won_now
    from .prize_outcomes import project_payouts
    latest = {}
    for payout in project_payouts(event, project).order_by("pk"):  # an earlier payout was replaced by the next one
        latest[(payout.prize_id, payout.recipient_id, payout.peoples_choice_standing_id)] = payout
    for payout in latest.values():
        recovery = recovery_of(payout)
        if recovery == "open":  # a People's choice payout (#181) is recovered, so it is settled here too
            if won_now(event, payout) is not None:
                close_recovery_row(event=event, payout=payout, actor=actor)
            continue
        if payout.award_id is None or not (
                recovery == "repaid" or HackathonPrizePayout.objects.filter(reverses=payout).exists()):
            continue
        row = _reinstated_row(event=event, payout=payout, actor=actor, resolves=None)
        tell_paid_again(event, payout, f"outcome:{row.pk}", reinstated=True)
