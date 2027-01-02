"""Paid claim retention is per recipient, across corrected results and reversals."""
from contextlib import contextmanager
from decimal import Decimal
from inspect import unwrap

import pytest
from django.utils import timezone

from apps.encryption.crypto import is_envelope
from apps.events.judging import payouts, prize_claims
from tests.events.prize_world_cx11a_a2 import paid, prize
from tests.events.route_helpers_cx11a_a2 import audits, command, model, participant, send
from tests.events.test_prize_member_preparation_cx11a import DETAILS, PAN, no_custody
from tests.events.test_prize_switch_session_order_cx11a import encrypted_pii, prepared_world  # noqa: F401
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def tenant_key_read(space):
    """Read decrypted claim evidence as an independent (non-events) process would: real key, events fence off.

    ``claim_key`` is a registered strict entry that needs a live admission; a test reading rows back after
    the request has no admission, so it uses the plain key preparation behind the wrapper.
    """
    return contextmanager(unwrap(prize_claims.claim_key))(space.pk, create=False)


def corrected(rows, award):
    result = model("EventResultRevision").objects.create(event=rows["event"], version=2,
        correction_of=award.result, algorithm_version="r4", aggregates={}, content_sha256="e" * 64,
        created_by=rows["role"].member, finalized_at=timezone.now())
    next_award = model("EventAward").objects.create(result=result, prize=award.prize,
        prize_name=award.prize_name, submission_snapshot=rows["snapshot"], rank=1)
    announcement = model("ResultAnnouncement").objects.create(event=rows["event"], result=result,
        published_by=rows["role"].member, published_at=timezone.now())
    model("ResultPublicationState").objects.filter(event=rows["event"]).update(current_announcement=announcement)
    return next_award


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("correction", [False, True])
@pytest.mark.parametrize("changed", ["details", "pan"])
def test_paid_winner_cannot_replace_pan_or_restore_routing_and_reversal_reopens(
        native, correction, changed, encrypted_pii, settings):
    space, _, _, rows = prepared_world(native, encrypted_pii)
    award, share, _ = prize(rows)
    actor, winner = rows["role"].member, rows["membership"].user
    client = participant(rows, native)
    settings.EVENT_PAYOUT_TENANT_POLICIES = {str(space.pk): {"templates": [["IN", "upi", "in_upi", 1]]}}
    encrypted_pii.close()
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk, "award_id": award.pk}
    original = command(0, country="IN", method="upi", details=DETAILS, pan=PAN)
    first = send(client, "member-prize-claim", kwargs, original)
    assert response_pair(first) == (200, None)
    verified = prize_claims.verify(rows["event"].pk, share.pk, actor=actor,
                                   data=command(first.data["version"]))
    assert (verified["state"], verified["verified"]) == ("verified", True)
    payout = paid(rows, award)
    assert (payout["recipient_id"], payout["amount"], payout["kind"]) == (winner.pk, "10.00", "payout")
    raw = model("HackathonPrizeClaim").objects.filter(share=share).values().get()
    assert raw["details"] == ""
    assert raw["cleared_at"] is not None
    assert is_envelope(raw["pan"])
    with tenant_key_read(space):
        assert model("HackathonPrizeClaim").objects.get(share=share).pan == PAN
    before = domain_snapshot()
    with no_domain_writes():
        replay = send(client, "member-prize-claim", kwargs, original)
    assert response_pair(replay) == (200, None)
    assert replay.data == first.data
    assert domain_snapshot() == before
    if correction:
        award = corrected(rows, award)
        kwargs["award_id"] = award.pk
    before = domain_snapshot()
    altered = command(raw["version"], country="IN", method="upi", details=DETAILS, pan=PAN)
    altered[changed] = {**DETAILS, "upi_id": "changed@bank"} if changed == "details" else "ABCDE9999F"
    for _ in range(2):
        with no_domain_writes():
            refused = send(client, "member-prize-claim", kwargs, {**altered, "operation_id": command()["operation_id"]})
        assert response_pair(refused) == (409, "payout_exists")
        assert model("HackathonPrizeClaim").objects.filter(share=share).values().get() == raw
        assert domain_snapshot() == before
    reversed_row = payouts.reverse_payout(rows["event"].pk, payout["id"], actor=actor,
                                          data=command(0, reason="Incorrect transfer recorded"))
    assert (reversed_row["kind"], reversed_row["reverses_id"]) == ("reversal", payout["id"])
    restored = send(client, "member-prize-claim", kwargs, altered)
    assert response_pair(restored) == (200, None)
    assert (restored.data["state"], restored.data["version"]) == ("submitted", raw["version"] + 1)
    assert audits(space, winner, "event.prize.claim_submitted").count() == 2
    no_custody(space)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("correction", [False, True])
def test_unpaid_teammate_can_submit_and_remove_own_claim_while_paid_record_is_retained(
        native, correction, encrypted_pii, settings):
    space, _, _, rows = prepared_world(native, encrypted_pii)
    actor, winner = rows["role"].member, rows["membership"].user
    # Seal a new revision with both recipients; never edit immutable snapshot evidence.
    snapshot = model("SubmissionSnapshot").objects.create(submission=rows["submission"], sequence=2,
        submitted_by=winner, sealed_member_ids=[winner.pk, actor.pk],
        project={"title": "Two winners"}, content_sha256="f" * 64)
    rows["submission"].current_snapshot = snapshot
    rows["submission"].save(update_fields=["current_snapshot"])
    rows["snapshot"] = snapshot
    award, paid_share, _ = prize(rows, claim=True)
    paid_share.amount = Decimal("5")
    paid_share.save(update_fields=["amount"])
    unpaid_share = model("HackathonPrizeShare").objects.create(event=rows["event"], makerspace=space,
        award=award, member=actor, amount=Decimal("5"), state="confirmed", proposed_by=actor)
    unpaid_claim = model("HackathonPrizeClaim").objects.create(event=rows["event"], makerspace=space,
        share=unpaid_share, country="IN", method="upi", template_key="in_upi", details='{"upi_id":"unpaid@bank"}',
        pan="ABCDE9999F", submitted_at=timezone.now())
    assert all(is_envelope(value) for value in model("HackathonPrizeClaim").objects.filter(
        pk=unpaid_claim.pk).values_list("details", "pan").get())
    payout = paid(rows, award)
    assert (payout["recipient_id"], payout["amount"]) == (winner.pk, "5.00")
    paid_raw = model("HackathonPrizeClaim").objects.filter(share=paid_share).values().get()
    payout_raw = model("HackathonPrizePayout").objects.values().get(pk=payout["id"])
    from apps.payments.models import LedgerEntry
    ledger_raw = LedgerEntry.objects.values().get(pk=payout["ledger_entry_id"])
    if correction:
        award = corrected(rows, award)
    client, paid_client = member_client(actor, native), participant(rows, native)
    settings.EVENT_PAYOUT_TENANT_POLICIES = {str(space.pk): {"templates": [["IN", "upi", "in_upi", 1]]}}
    encrypted_pii.close()
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk, "award_id": award.pk}
    submitted = send(client, "member-prize-claim", kwargs,
                     command(0, country="IN", method="upi", details=DETAILS, pan="ABCDE9999F"))
    assert response_pair(submitted) == (200, None)
    removed = send(client, "member-prize-claim-remove", kwargs, command(submitted.data["version"]))
    assert response_pair(removed) == (200, None)
    assert removed.data["state"] == "not_given"
    with tenant_key_read(space):
        cleared = model("HackathonPrizeClaim").objects.get(pk=unpaid_claim.pk)
        assert (cleared.details, cleared.pan) == ("", "")
    assert audits(space, actor, "event.prize.claim_removed").count() == 1
    assert model("HackathonPrizeClaim").objects.filter(share=paid_share).values().get() == paid_raw
    assert model("HackathonPrizePayout").objects.values().get(pk=payout["id"]) == payout_raw
    assert LedgerEntry.objects.values().get(pk=payout["ledger_entry_id"]) == ledger_raw
    before = domain_snapshot()
    with no_domain_writes():
        refused = send(paid_client, "member-prize-claim-remove", kwargs, command())
    assert response_pair(refused) == (409, "payout_exists")
    assert domain_snapshot() == before
    assert audits(space, winner, "event.prize.claim_removed").count() == 0
    no_custody(space)
