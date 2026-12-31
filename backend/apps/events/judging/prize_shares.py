"""Hack-money G3: per-member prize splits (`events.prize_claims`).

A team decides how to share a cash prize. The LEADER proposes a split over the sealed members of
the winning snapshot; each member confirms (or declines) in the app. Staff may instead record a
split already confirmed (they heard it in the room). The leader's own share is confirmed when
proposed. Shares never exceed the prize amount. After a payout, only declined shares may be reallocated.

With no shares the L21b default is unchanged: one payout, to the leader. Nothing here moves money:
each confirmed share is later paid by its own hand-recorded payout row.
"""

from django.utils.translation import gettext
from decimal import Decimal

from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from .boundary import command, mutation
from .prize_access import recorder_owner
from .errors import ProgrammeError
from .models_prize_money import HackathonPrizeShare
from .ports import runtime
from .serializers import validated
from .serializers_prize import ShareRespondInput, SplitInput


def _held(award):
    """{member: amount} of the shares that are not declined; the value is (amount, state)."""
    from .payout_split import lineage_shares
    return {row.member_id: (row.amount, row.state) for row in lineage_shares(award)
            if row.member_id is not None and row.state != "declined"}


def _tell_changes(event, before, after, *, actor, ref_id, recorded):
    """Tell each member whose share was taken away, and (when staff recorded the split) whose share was set.

    A member proposed a new share is asked to confirm it by the proposal notice instead. The one who made the
    change is not told. ``ref_id`` is the change's audit row, so a replayed command tells nobody twice.
    """
    from apps.payments.money import money_text
    from .options import currency
    from .prize_notices import prize_step_notice
    money = currency(event.makerspace).upper()

    def text(held):
        return f"{money} {money_text(held[0])}" if held else ""

    for member_id in set(before) | (set(after) if recorded else set()):
        old, new = before.get(member_id), after.get(member_id)
        if member_id == actor.pk or old == new or (new and not recorded):
            continue
        prize_step_notice(event, member_id, "prize_split_changed", ref_id, old=text(old), new=text(new))


def require_claims(event):
    from .feature import require_capability
    require_capability(event, "events.prize_payouts")
    require_capability(event, "events.prize_claims")


def award_total(award):
    if award.prize.kind != "cash" or award.prize.funding != "space":
        raise ProgrammeError("prize_not_split", gettext("Only a cash prize the space pays can be split."))
    if not award.prize.amount_per_winner:
        raise ProgrammeError("prize_amount_required", gettext("Set the prize amount before splitting it."))
    return award.prize.amount_per_winner


def leader_of(snapshot):
    from .payouts import _leader
    return _leader(snapshot)


def has_standing_payout(award):
    from .prize_lineage import standing_payouts
    return standing_payouts(award).exists()


def _validate_rows(award, snapshot, rows):
    total = award_total(award)
    from .prize_precision import require_precision
    for row in rows:
        require_precision("shares", row["amount"], award.prize.event.makerspace)
    members = [row["member_id"] for row in rows]
    if len(set(members)) != len(members) or not set(members) <= set(snapshot.member_ids):
        raise ValidationError({"shares": gettext("Split the prize between members of the winning team, once each.")})
    if sum((Decimal(row["amount"]) for row in rows), Decimal("0")) > total:
        raise ValidationError({"shares": gettext('The shares add up to more than the prize ({total}).').format(total=total)})


def _share_audit(shares):
    return [{"member_id": share.member_id, "amount": str(share.amount), "state": share.state} for share in shares]


def _keep_paid_claims(award, replaceable):
    """Drop the shares a new split replaces, except those of members with a payout on record: {member: share}.

    Deleting a share deletes its claim, and with it the tax number the space keeps for a payment it made, also
    when that payment came back later. Such a share is used again, or stays as declined when the new split leaves
    its member out; a declined share is never paid."""
    from .models_payouts import HackathonPrizePayout
    from .prize_lineage import lineage_ids
    on_record = set(HackathonPrizePayout.objects.filter(
        award_id__in=lineage_ids(award), kind="payout").values_list("recipient_id", flat=True))
    kept = {}
    for share in list(replaceable):
        if share.member_id not in on_record:
            share.delete()
            continue
        share.state, share.confirmed_at, share.version = "declined", None, share.version + 1
        share.save()
        kept.setdefault(share.member_id, share)
    return kept


def _replace(event, award, rows, *, actor, confirmed_for):
    from .models_prize_money import HackathonPrizeOutcome
    from .payout_split import lineage_shares
    from .prize_lineage import lineage_ids, standing_payouts

    shares = lineage_shares(award)
    existing = list(shares.order_by("pk"))
    paid = dict(standing_payouts(award).values_list("recipient_id", "amount"))
    retained = []
    replaceable = shares
    if paid:
        retained = [share for share in existing if share.state != "declined" or share.member_id in paid]
        protected = {share.member_id for share in retained} | set(paid)
        if len(retained) == len(existing) or any(row["member_id"] in protected for row in rows):
            raise ProgrammeError("payout_exists", gettext("Only declined shares can be changed after a payout."))
        reserved = sum((paid.get(share.member_id, share.amount) for share in retained), Decimal("0"))
        if reserved + sum((row["amount"] for row in rows), Decimal("0")) > award_total(award):
            raise ValidationError({"shares": gettext("The new shares exceed the prize amount still available.")})
        replaceable = shares.exclude(pk__in=[share.pk for share in retained])
    # A closed recovery fixes nothing: the money came back, or it is the team's again (screens-03-r4 F3).
    if HackathonPrizeOutcome.objects.filter(award_id__in=lineage_ids(award)).filter(
            Q(kind__in=("fulfilled", "sponsor_paid", "forfeited"))
            | Q(kind="recovery_opened", resolution__isnull=True)).exists():
        raise ProgrammeError("already_settled", gettext("This prize has a recorded outcome; its split is fixed."))
    kept = _keep_paid_claims(award, replaceable)
    now = timezone.now()
    made = []
    for row in rows:
        confirmed = row["member_id"] in confirmed_for
        share = kept.pop(row["member_id"], None) or HackathonPrizeShare(
            event=event, makerspace=event.makerspace, award=award, member_id=row["member_id"], version=0)
        share.amount, share.state = row["amount"], "confirmed" if confirmed else "proposed"
        share.proposed_by, share.confirmed_at, share.version = actor, now if confirmed else None, share.version + 1
        share.save()
        made.append(share)
    return made, _share_audit(existing), _share_audit([*retained, *made])


def winning_owner(event, award_id, actor):
    """Authorize published, sealed membership and live leadership using metadata only."""
    from types import SimpleNamespace
    from apps.events.submissions.models_projects import SubmissionSnapshot
    from .models_results import EventAward, ResultPublicationState
    result_id = ResultPublicationState.objects.filter(event=event).values_list(
        "current_announcement__result_id", flat=True).first()
    award = EventAward.objects.filter(pk=award_id, result_id=result_id, result__event=event).first() if result_id else None
    if award is None:
        raise Http404
    snapshot = SubmissionSnapshot.objects.filter(pk=award.submission_snapshot_id,
        submission__event=event).values("sealed_member_ids", "submission__team_id").first()
    if snapshot is None or actor.pk not in snapshot["sealed_member_ids"]:
        raise Http404
    subject = SimpleNamespace(member_ids=snapshot["sealed_member_ids"], team_id=snapshot["submission__team_id"])
    if leader_of(subject) != actor.pk:
        raise ProgrammeError("leader_required", gettext("Only the team leader proposes the split."), status=403)
    return award


def share_owner(event, share_id, actor):
    if not HackathonPrizeShare.objects.filter(event=event, pk=share_id, member=actor).exists():
        raise Http404


def propose(event_id, award_id, *, actor, data):
    """The winning team's leader proposes the split (member route)."""
    from .payouts import _published_award
    values = validated(SplitInput, data)
    with mutation(event_id, actor, owner=True, gate=lambda event: winning_owner(event, award_id, actor),
                  capability_command="judging.prize_shares.propose", capability_context={'data': data}) as (event, _):
        require_claims(event)

        def run():
            award = _published_award(event, award_id)
            snapshot = runtime().snapshot(award.submission_snapshot_id)
            if actor.pk not in snapshot.member_ids:
                raise Http404
            if leader_of(snapshot) != actor.pk:
                raise ProgrammeError("leader_required", gettext("Only the team leader proposes the split."), status=403)
            _validate_rows(award, snapshot, values["shares"])
            held = _held(award)
            shares, before, after = _replace(event, award, values["shares"], actor=actor, confirmed_for={actor.pk})
            receipt = record(actor, "event.prize.split_proposed", makerspace=event.makerspace, target=award,
                   meta={"event_id": event.pk, "award_id": award.pk, "shares": len(after),
                         "before": before, "after": after})
            from .prize_notices import prize_step_notice
            for share in shares:  # each other member is asked to confirm their share
                if share.state == "proposed":
                    # A share kept for its payout record is proposed again under the same id: key it by version too.
                    ref = share.pk if share.version == 1 else f"{share.pk}.{share.version}"
                    prize_step_notice(event, share.member_id, "prize_split_proposed", ref)
            _tell_changes(event, held, _held(award), actor=actor, ref_id=receipt.pk, recorded=False)
            return award_projection(award)
        return command(event, actor, values, path=f"prize-awards/{award_id}/split", run=run)


def record_split(event_id, award_id, *, actor, data):
    """Staff record a split the team agreed in person: every share is confirmed at once."""
    from .payouts import _published_award, require_recorder
    values = validated(SplitInput, data)
    with mutation(event_id, actor, owner=True, gate=lambda event: recorder_owner(event, actor, award_id=award_id),
                  capability_command="judging.prize_shares.record_split", capability_context={'data': data}) as (event, _):
        require_recorder(actor, event)
        require_claims(event)

        def run():
            award = _published_award(event, award_id)
            snapshot = runtime().snapshot(award.submission_snapshot_id)
            _validate_rows(award, snapshot, values["shares"])
            members = {row["member_id"] for row in values["shares"]}
            held = _held(award)
            _, before, after = _replace(event, award, values["shares"], actor=actor, confirmed_for=members)
            receipt = record(actor, "event.prize.split_recorded", makerspace=event.makerspace, target=award,
                   meta={"event_id": event.pk, "award_id": award.pk, "shares": len(after),
                         "before": before, "after": after})
            _tell_changes(event, held, _held(award), actor=actor, ref_id=receipt.pk, recorded=True)
            return award_projection(award)
        return command(event, actor, values, path=f"prize-awards/{award_id}/split", run=run)


def respond(event_id, share_id, *, actor, data, accept):
    """A member confirms or declines their proposed share."""
    values = validated(ShareRespondInput, data)
    with mutation(event_id, actor, owner=True, gate=lambda event: share_owner(event, share_id, actor),
                  capability_command="judging.prize_shares.respond", capability_context={'data': data}) as (event, _):
        require_claims(event)

        def run():
            share = HackathonPrizeShare.objects.select_for_update().filter(event=event, pk=share_id,
                                                                          member=actor).first()
            if share is None:
                raise Http404
            if share.version != values["expected_version"]:
                raise ProgrammeError("stale_version", gettext("This share changed."), current_version=share.version)
            if share.state != "proposed":
                raise ProgrammeError("invalid_transition", gettext("Only a proposed share can be answered."))
            share.state = "confirmed" if accept else "declined"
            share.confirmed_at = timezone.now() if accept else None
            share.version += 1
            share.save()
            if accept:  # Literal actions, so the audit catalogue labels each one.
                record(actor, "event.prize.share_confirmed", makerspace=event.makerspace, target=share,
                       meta={"event_id": event.pk, "award_id": share.award_id, "share_id": share.pk})
            else:
                record(actor, "event.prize.share_declined", makerspace=event.makerspace, target=share,
                       meta={"event_id": event.pk, "award_id": share.award_id, "share_id": share.pk})
            return award_projection(share.award)
        return command(event, actor, values, path=f"prize-shares/{share_id}/{'confirm' if accept else 'decline'}", run=run)


def share_projection(share):
    return {"id": share.pk, "award_id": share.award_id, "member_id": share.member_id, "amount": share.amount,
            "state": share.state, "version": share.version, "confirmed_at": share.confirmed_at}


def award_projection(award):
    from .payout_split import lineage_shares
    shares = lineage_shares(award).order_by("pk")
    return {"award_id": award.pk, "prize_name": award.prize_name, "total": award.prize.amount_per_winner,
            "shares": [share_projection(row) for row in shares],
            "split_open": not has_standing_payout(award) or shares.filter(state="declined").exists()}
