"""D02 round 11 family I: prize claim verification and prize recovery resolution (finance).

Both routes act on money rows that follow a PUBLISHED result: a confirmed ``HackathonPrizeShare`` and its submitted
``HackathonPrizeClaim`` (verify), or a recorded payout whose recovery was opened (resolve). The judging/result/payout
writers are the real ones (``judging``, ``record_payout``, ``open_recovery_row``); the share and claim rows have no
admin writer outside the winner's own claim flow, so they are created as ``tests/events/prize_world_cx11a_a2.py::prize``
creates them.
"""
from datetime import date
from decimal import Decimal

from django.utils import timezone

ADMIN = "/api/v1/admin/events/<int:pk>/"
VERIFY = ADMIN + "prize-shares/<int:share_id>/verify/"
RESOLVE = ADMIN + "prize-outcomes/<int:outcome_id>/resolve/"
DETAILS = '{"holder_name":"D02 winner","upi_id":"winner@bank"}'


def _published(world):
    from tests.census.adapters.d02_judging_world import judging
    judging(world, finalized=True, published=True)
    return world.objects["award"]


def _share_and_claim(world, *, member, verified_by=None, tag):
    from apps.events.models import HackathonPrizeClaim, HackathonPrizeShare
    award, event = _published(world), world.objects["event"]
    share = HackathonPrizeShare.objects.create(event=event, makerspace=event.makerspace, award=award, member=member,
        amount=Decimal(award.prize.amount_per_winner), state="confirmed", proposed_by=world.actor,
        confirmed_at=timezone.now())
    claim = HackathonPrizeClaim.objects.create(event=event, makerspace=event.makerspace, share=share, country="IN",
        method="upi", template_key="in_upi", details=DETAILS, pan="ABCDE1234F", submitted_at=timezone.now(),
        verified_at=timezone.now() if verified_by else None, verified_by=verified_by)
    world.objects.update({"d02i_share_" + tag: share, "d02i_claim_" + tag: claim})
    return share, claim


def verify_world(world, operation, actor):
    """An unverified, submitted claim of a winner other than the verifying finance actor."""
    if "d02i_share" in world.objects:
        return
    from tests.events.checkin_helpers import make_member
    share, claim = _share_and_claim(world, member=make_member(world.space, username="d02-claim-winner"), tag="v")
    world.objects.update(d02i_share=share, d02i_claim=claim)


def recovery_world(world, operation, actor):
    """The leader's payout (verified by someone else, so the second-person rule holds), then a result-correction recovery."""
    if "d02i_outcome" in world.objects:
        return
    from apps.events.judging.payouts import record_payout
    from apps.events.judging.prize_outcomes import open_recovery_row
    from apps.events.models import HackathonPrizePayout
    from tests.census.adapters.d02_workflow_worlds import envelope
    from tests.events.checkin_helpers import make_member
    verifier = make_member(world.space, username="d02-claim-verifier")
    _share_and_claim(world, member=actor, verified_by=verifier, tag="r")
    award, event = world.objects["award"], world.objects["event"]
    record_payout(event.pk, actor=actor, data=envelope(0, award_id=award.pk, method="bank_transfer",
        reference="D02 payout", paid_on=date.today().isoformat(), tds_amount="0"))
    payout = HackathonPrizePayout.objects.get(event=event, award=award, kind="payout")
    world.objects["d02i_outcome"] = open_recovery_row(event=event, payout=payout, actor=actor,
        note="D02 result corrected after payout", reason="result_corrected")


def _claim_version(world, operation, serializer, bindings):
    claim = world.objects["d02i_claim"]
    claim.refresh_from_db()
    return {"expected_version": claim.version}


def _resolve_values(world, operation, serializer, bindings):
    """Waived (a note, no ledger receipt): the repaid branch writes a ledger entry that needs its own method/receipt."""
    return {"expected_version": 0, "outcome": "waived", "note": "D02 waived after review",
            "happened_on": date.today().isoformat()}


HOOKS = {VERIFY: verify_world, RESOLVE: recovery_world}
VALUES = {VERIFY: _claim_version, RESOLVE: _resolve_values}
