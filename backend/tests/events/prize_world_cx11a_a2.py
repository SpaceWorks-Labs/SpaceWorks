"""A2 published award, optional shares and actual ledger-backed payout setup."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from tests.events.route_helpers_cx11a_a2 import command, model


def prize(rows, *, claim=False, proposed=False, old=False, item=False):
    event, actor, space = rows["event"], rows["role"].member, rows["space"]
    row = rows["prize"]
    row.amount_per_winner, row.kind = Decimal("10"), "item" if item else "cash"
    row.save(update_fields=["amount_per_winner", "kind"])
    result = model("EventResultRevision").objects.create(event=event, version=1, algorithm_version="a2",
        aggregates={}, content_sha256="d" * 64, created_by=actor, finalized_at=timezone.now())
    award = model("EventAward").objects.create(result=result, prize=row, prize_name=row.name,
        submission_snapshot=rows["snapshot"], rank=1)
    announcement = model("ResultAnnouncement").objects.create(event=event, result=result, published_by=actor,
        published_at=timezone.now() - timedelta(days=3) if old else timezone.now())
    model("ResultPublicationState").objects.create(event=event, current_announcement=announcement)
    model("HackathonProgrammeOptions").objects.create(event=event, prize_claim_days=1 if old else None)
    share = model("HackathonPrizeShare").objects.create(event=event, makerspace=space, award=award,
        member=rows["membership"].user, amount=Decimal("10"), state="proposed" if proposed else "confirmed",
        proposed_by=actor)
    claim_row = None
    if claim:
        claim_row = model("HackathonPrizeClaim").objects.create(event=event, makerspace=space, share=share,
            country="IN", method="upi", template_key="in_upi", details='{"holder_name":"A2 winner","upi_id":"winner@bank"}',
            pan="ABCDE1234F", submitted_at=timezone.now(), verified_at=timezone.now(), verified_by=actor)
    return award, share, claim_row


def paid(rows, award):
    from apps.events.judging.payouts import record_payout
    return record_payout(rows["event"].pk, actor=rows["role"].member, data=command(0,
        award_id=award.pk, method="bank_transfer", reference="A2 retained payment",
        paid_on=timezone.localdate().isoformat(), tds_amount="0"))
