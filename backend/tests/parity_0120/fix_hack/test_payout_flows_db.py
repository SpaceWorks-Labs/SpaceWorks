"""Decision 301 review (FIX-HACK): prize money flows against the real database.

judged result -> payout -> corrected result published -> no second payout, a recovery opened and notified;
the reversal block; the verified-claim rule and maker-checker (with the single-finance exemption);
currency precision; part-paid pool; prize amount lock.
Written without running (no Docker in the lane); the hack-money `world` fixture is reused as is.
"""
from dataclasses import replace
from decimal import Decimal

import pytest
from rest_framework.exceptions import ValidationError

from apps.events.judging import payouts, prize_claims, prize_outcomes, prize_reads, prize_shares
from apps.events.judging.definitions_workflow import save_definition
from apps.events.judging.errors import ProgrammeError
from apps.events.judging.models_definitions import HackathonPrize
from apps.events.judging.models_payouts import HackathonPrizePayout
from apps.events.judging.models_prize_money import HackathonPrizeClaim, HackathonPrizeOutcome, HackathonPrizeShare
from apps.events.judging.models_results import EventAward, EventResultRound
from apps.events.judging.results_workflow import finalize, publish
from tests.events.collab_helpers import make_staff
from tests.hackmoney_local.helpers import command, world  # noqa: F401
from tests.hackmoney_local.prize_helpers import accept_payees, payee, user, winning_award

pytestmark = pytest.mark.django_db(transaction=True)  # a claim prepares its tenant key outside any transaction


@pytest.fixture(autouse=True)
def pii_key(settings):
    from cryptography.fernet import Fernet
    settings.PII_KEY_BROKER = "local"
    settings.PII_MASTER_KEY = Fernet.generate_key().decode()
    settings.PII_SEARCH_HASH_KEY = ""
    from apps.encryption.cache import dek_cache
    dek_cache.clear()


def claim_verified(world, settings, award, members, *, verifier):
    """The leader gives payee details and `verifier` checks them (the real claim flow)."""
    accept_payees(settings, world)
    prize_claims.submit(world.event.pk, award.pk, actor=user(members[0]), data=command(0, **payee()))
    share = HackathonPrizeShare.objects.get(award=award, member_id=members[0])
    claim = HackathonPrizeClaim.objects.get(share=share)
    prize_claims.verify(world.event.pk, share.pk, actor=verifier, data=command(claim.version))
    return share


def record(world, award, *, actor, **fields):
    data = command(0, award_id=award.pk, method="bank_transfer", reference="UTR-1", paid_on="2026-11-05", **fields)
    return payouts.record_payout(world.event.pk, actor=actor, data=data)


def correct_and_publish(world, award, snapshot_id):
    """A result correction (new award rows) naming `snapshot_id` for the same prize, announced."""
    round_ids = list(EventResultRound.objects.filter(result=award.result).values_list("round_id", flat=True))
    result = finalize(world.event.pk, actor=world.manager, correction=True, data=command(
        award.result.version, round_ids=round_ids, integrity_reviewed=True, reason="Judging error",
        awards=[{"prize_id": award.prize_id, "snapshot_id": snapshot_id, "rank": 1}]))
    publish(world.event.pk, actor=world.manager, data=command(result["version"], result_revision_id=result["id"]))
    return EventAward.objects.get(result_id=result["id"])


@pytest.fixture
def paid(world, settings):
    """A verified claim (checked by a second finance person), then the payout recorded by the manager."""
    award, members = winning_award(world, second_member=False)
    checker = make_staff(world.space, username="fin-checker")
    claim_verified(world, settings, award, members, verifier=checker)
    row = record(world, award, actor=world.manager)
    return world, award, members, row


# --- correction after a payout ---------------------------------------------------------------------

def test_a_correction_that_keeps_the_team_never_re_opens_the_paid_prize(paid):
    world, award, members, row = paid
    new_award = correct_and_publish(world, award, award.submission_snapshot_id)
    assert new_award.pk != award.pk
    listed = {entry["id"]: entry for entry in payouts.payable_awards(world.event)}
    assert listed[new_award.pk]["paid"] is True and listed[new_award.pk]["status"] == "paid"
    with pytest.raises(ProgrammeError) as twice:
        record(world, new_award, actor=world.manager)
    assert twice.value.detail["code"] == "payout_exists"
    assert HackathonPrizePayout.objects.filter(kind="payout", reversal__isnull=True).count() == 1
    assert not HackathonPrizeOutcome.objects.filter(kind="recovery_opened").exists()
    assert prize_reads.prize_pool(world.event)["owed"] == Decimal("0.00")


def test_a_correction_starts_from_named_awards_that_say_what_was_paid(paid):
    from apps.events.judging.prize_lineage import result_awards
    world, award, members, row = paid
    entry = next(item for item in result_awards(award.result) if item["prize_id"] == award.prize_id)
    assert entry["paid"] is True and entry["snapshot_id"] == award.submission_snapshot_id
    assert entry["title"] and entry["prize_name"] == award.prize_name


def test_a_correction_says_which_winner_can_no_longer_win(paid):
    """screens-03-r2 F3."""
    from apps.events.judging.prize_lineage import result_awards
    from apps.events.submissions.models_stages import SubmissionStageEntry
    world, award, members, row = paid
    submission = award.submission_snapshot.submission
    # Only the project's current snapshot can still win; the shared fixture leaves it unset.
    type(submission).objects.filter(pk=submission.pk).update(current_snapshot=award.submission_snapshot)

    def eligible():
        return next(item for item in result_awards(award.result) if item["prize_id"] == award.prize_id)["eligible"]

    assert eligible() is True
    SubmissionStageEntry.objects.filter(submission=submission).update(triage="ineligible")
    type(submission).objects.filter(pk=submission.pk).update(triage="ineligible")
    assert eligible() is False


def test_the_money_lists_name_the_person_and_the_prize(paid):
    world, award, members, row = paid
    winner = user(members[0])
    name = winner.display_name or winner.username
    listed, awards = payouts.listing(world.event.pk, actor=world.manager)
    assert next(item for item in listed if item["id"] == row["id"])["recipient_name"] == name
    assert {share["member_name"] for item in awards for share in item["shares"]} == {name}
    team = next(item for item in awards if item["id"] == award.pk)["members"]
    assert name in {person["member_name"] for person in team} and all(person["member_name"] for person in team)
    claim, = prize_reads.staff_claims(world.event, actor=world.manager)
    assert (claim["member_name"], claim["prize_name"]) == (name, award.prize_name)


def test_a_correction_that_drops_the_paid_team_opens_a_recovery_and_tells_the_winner(
        paid, monkeypatch, django_capture_on_commit_callbacks):
    world, award, members, row = paid
    sent = []
    monkeypatch.setattr("apps.events.judging.prize_notices.emit", lambda **kw: sent.append(kw))
    other_snapshot = next(pk for pk in world.snapshots if pk != award.submission_snapshot_id)
    with django_capture_on_commit_callbacks(execute=True):
        correct_and_publish(world, award, other_snapshot)
    recovery = HackathonPrizeOutcome.objects.get(kind="recovery_opened")
    assert recovery.payout_id == row["id"] and recovery.amount == Decimal(row["amount"])
    assert [(call["event"], call["recipient"].pk) for call in sent] == [("prize_recovery_opened", members[0])]
    assert "recovery" in sent[0]["rendered"]()["text"].lower()
    # the money stays owed back: the paid amount is not re-opened as owed on the old team's prize
    assert HackathonPrizePayout.objects.filter(pk=row["id"], kind="payout").exists()


def test_a_payout_cannot_be_reversed_while_its_recovery_is_open(paid, monkeypatch):
    world, award, members, row = paid
    monkeypatch.setattr("apps.events.judging.prize_notices.emit", lambda **kw: None)
    other_snapshot = next(pk for pk in world.snapshots if pk != award.submission_snapshot_id)
    correct_and_publish(world, award, other_snapshot)
    listed, _awards = payouts.listing(world.event.pk, actor=world.manager)
    assert next(entry for entry in listed if entry["id"] == row["id"])["allowed_actions"] == []
    with pytest.raises(ProgrammeError) as blocked:
        payouts.reverse_payout(world.event.pk, row["id"], actor=world.manager, data=command(0, reason="Wrong account"))
    assert blocked.value.detail["code"] == "recovery_open"
    opened = HackathonPrizeOutcome.objects.get(kind="recovery_opened")
    prize_outcomes.resolve_recovery(world.event.pk, opened.pk, actor=world.manager, data=command(
        0, outcome="waived", note="Agreed with the team", happened_on="2026-11-06"))
    reversal = payouts.reverse_payout(world.event.pk, row["id"], actor=world.manager, data=command(0, reason="Wrong account"))
    assert reversal["kind"] == "reversal"


# --- verified claim and maker-checker ---------------------------------------------------------------

def test_a_payout_needs_a_verified_claim(world, settings):
    award, members = winning_award(world, second_member=False)
    with pytest.raises(ProgrammeError) as none_given:
        record(world, award, actor=world.manager)
    assert none_given.value.detail["code"] == "claim_not_verified"
    accept_payees(settings, world)
    prize_claims.submit(world.event.pk, award.pk, actor=user(members[0]), data=command(0, **payee()))
    with pytest.raises(ProgrammeError) as unverified:
        record(world, award, actor=world.manager)
    assert unverified.value.detail["code"] == "claim_not_verified"


def test_the_verifier_cannot_record_the_payout_when_a_second_finance_person_exists(world, settings):
    award, members = winning_award(world, second_member=False)
    second = make_staff(world.space, username="fin-second")
    claim_verified(world, settings, award, members, verifier=world.manager)
    with pytest.raises(ProgrammeError) as same:
        record(world, award, actor=world.manager)
    assert same.value.detail["code"] == "same_person_verified"
    assert record(world, award, actor=second)["kind"] == "payout"  # the second person may


def test_a_single_finance_person_may_verify_and_record(world, settings):
    award, members = winning_award(world, second_member=False)
    claim_verified(world, settings, award, members, verifier=world.manager)
    assert record(world, award, actor=world.manager)["kind"] == "payout"


# --- precision, reference, pool, lock ------------------------------------------------------------------

def test_an_amount_finer_than_the_currency_and_a_blank_reference_are_refused(world, settings):
    award, members = winning_award(world, second_member=False)
    claim_verified(world, settings, award, members, verifier=make_staff(world.space, username="fin-precision"))
    with pytest.raises(ValidationError):
        record(world, award, actor=world.manager, amount="10.005")  # a thousandth of a rupee does not exist
    with pytest.raises(ValidationError):
        payouts.record_payout(world.event.pk, actor=world.manager, data=command(
            0, award_id=award.pk, method="cash", reference="  ", paid_on="2026-11-06"))
    assert not HackathonPrizePayout.objects.exists()


def test_the_pool_counts_a_part_paid_prize_by_what_is_still_unpaid(world, settings):
    award, members = winning_award(world)  # two members
    rows = [{"member_id": members[0], "amount": "600.00"}, {"member_id": members[1], "amount": "400.00"}]
    prize_shares.record_split(world.event.pk, award.pk, actor=world.manager, data=command(0, shares=rows))
    checker = make_staff(world.space, username="fin-pool")
    claim_verified(world, settings, award, members, verifier=checker)
    record(world, award, actor=world.manager, recipient_id=members[0])
    assert prize_reads.prize_pool(world.event)["owed"] == Decimal("400.00")


def test_a_prize_amount_and_kind_are_fixed_once_a_payout_exists(paid):
    world, award, members, row = paid
    prize = HackathonPrize.objects.get(pk=award.prize_id)
    with pytest.raises(ProgrammeError) as locked:
        save_definition(world.event.pk, actor=world.manager, kind="prizes", object_id=prize.pk,
                        data=command(prize.version, amount_per_winner="5000.00"))
    assert locked.value.status_code == 409 and locked.value.detail["code"] == "prize_locked"
    with pytest.raises(ProgrammeError):
        save_definition(world.event.pk, actor=world.manager, kind="prizes", object_id=prize.pk,
                        data=command(prize.version, kind="item"))


# --- paid once, to be paid again (decision 2354, screens-03-r4) ------------------------------------------------

def with_stage(world, award):
    """The winning project with a stage entry, so staff can disqualify and reinstate it with the real actions."""
    from datetime import timedelta
    from django.utils import timezone
    from apps.events.hackathons.admission_models import HackathonConfig
    from apps.events.submissions.models_stages import SnapshotStage, SubmissionStage, SubmissionStageEntry
    # Staff moderation is a programme action: it needs the event's programme to be open.
    HackathonConfig.objects.get_or_create(event=world.event, defaults={"enabled": True})
    snapshot = award.submission_snapshot
    project = snapshot.submission
    stage = SubmissionStage.objects.create(event=world.event, position=1, name="Final build",
                                           deadline=world.event.ends_at - timedelta(minutes=10))
    SubmissionStageEntry.objects.create(submission=project, stage=stage, current_snapshot=snapshot,
                                        submitted_at=timezone.now(), triage="eligible")
    SnapshotStage.objects.create(snapshot=snapshot, stage=stage)
    type(project).objects.filter(pk=project.pk).update(current_snapshot=snapshot)
    return project


def moderate(world, project, action, **fields):
    from uuid import uuid4
    from apps.events.submissions import moderation
    project.refresh_from_db()
    return getattr(moderation, action)(actor=world.manager, event_id=world.event.pk, submission_id=project.pk,
                                       operation_id=uuid4(), expected_version=project.version, reason="Reviewed", **fields)


def paid_back(world):
    opened = HackathonPrizeOutcome.objects.get(kind="recovery_opened", resolution__isnull=True)
    return prize_outcomes.resolve_recovery(world.event.pk, opened.pk, actor=world.manager, data=command(
        0, outcome="repaid", method="bank_transfer", reference="RET-1", happened_on="2026-11-06"))


@pytest.fixture
def split_paid(world, settings, monkeypatch):
    """Two members share the prize; the leader claimed in time and was paid. Then the claim window closed."""
    from datetime import timedelta
    from django.utils import timezone
    from apps.events.judging import options
    award, members = winning_award(world)
    project = with_stage(world, award)
    options.update(world.event.pk, actor=world.manager, data=command(0, prize_claim_days=14))
    prize_shares.record_split(world.event.pk, award.pk, actor=world.manager, data=command(0, shares=[
        {"member_id": members[0], "amount": "600.00"}, {"member_id": members[1], "amount": "400.00"}]))
    checker = make_staff(world.space, username="fin-again")
    share = claim_verified(world, settings, award, members, verifier=checker)
    first = record(world, award, actor=world.manager, recipient_id=members[0])
    monkeypatch.setattr(prize_claims, "claim_deadline", lambda event: timezone.now() - timedelta(days=1))
    sent = []
    monkeypatch.setattr("apps.events.judging.prize_notices.emit",
                        lambda **kw: sent.append((kw["event"], kw["recipient"].pk)))
    return world, award, members, project, checker, share, first, sent


@pytest.mark.parametrize("way", ["reversed", "reinstated"])
def test_a_winner_whose_payment_did_not_stand_claims_again_after_the_window_closed(split_paid, settings, way):
    from django.utils import timezone
    world, award, members, project, checker, share, first, sent = split_paid
    if way == "reversed":
        payouts.reverse_payout(world.event.pk, first["id"], actor=world.manager, data=command(0, reason="Bank sent it back"))
    else:
        moderate(world, project, "triage", triage="ineligible")
        paid_back(world)
        assert ("prize_claim_reopened", members[0]) not in sent  # disqualified: nothing to claim yet
        moderate(world, project, "reinstate")
        assert HackathonPrizeOutcome.objects.get(kind="reinstated").payout_id == first["id"]
    assert sent.count(("prize_claim_reopened", members[0])) == 1
    with pytest.raises(ProgrammeError) as no_details:
        record(world, award, actor=world.manager, recipient_id=members[0])
    assert no_details.value.detail["code"] == "claim_not_verified"

    mine = next(row for row in prize_reads.my_prizes(user(members[0]), world.space.pk) if row["award_id"] == award.pk)
    assert mine["paid_before"] and "claim" in mine["allowed_actions"] and mine["claim_deadline"] > timezone.now()
    assert mine["kept_payee"] == {"country": "IN", "method": "upi", "tax_id_on_file": False}
    rows = {row["member_id"]: row for row in prize_reads.staff_claims(world.event, actor=world.manager)}
    assert (rows[members[0]]["paid_before"], rows[members[1]]["paid_before"]) == (True, False)
    assert rows[members[0]]["claim_deadline"] > timezone.now() > rows[members[1]]["claim_deadline"]
    listed = next(row for row in payouts.payable_awards(world.event) if row["id"] == award.pk)
    assert {row["member_id"]: row["paid_before"] for row in listed["shares"]} == {members[0]: True, members[1]: False}

    def forfeit(share_id):
        return prize_outcomes.forfeit(world.event.pk, award.pk, actor=world.manager,
                                      data=command(0, share_id=share_id, note="No answer"))
    with pytest.raises(ProgrammeError) as still_open:
        forfeit(share.pk)
    assert still_open.value.detail["code"] == "claim_window_open"

    claim_verified(world, settings, award, members, verifier=checker)
    second = record(world, award, actor=world.manager, recipient_id=members[0])
    assert second["id"] != first["id"] and second["replaces_id"] == (first["id"] if way == "reinstated" else None)
    # The member who never claimed keeps the ordinary window: closed, and staff may forfeit the share.
    with pytest.raises(ProgrammeError) as closed:
        prize_claims.submit(world.event.pk, award.pk, actor=user(members[1]), data=command(0, **payee()))
    assert closed.value.detail["code"] == "claim_window_closed"
    assert forfeit(HackathonPrizeShare.objects.get(award=award, member_id=members[1]).pk)["kind"] == "forfeited"


def test_reinstating_settles_what_was_owed_back_and_a_later_disqualification_asks_for_it_again(paid, monkeypatch):
    """screens-03-r4 F2, with the real disqualify and reinstate actions."""
    from apps.operations.reports_prizes_owed import build_prizes_owed
    world, award, members, row = paid
    sent = []
    monkeypatch.setattr("apps.events.judging.prize_notices.emit", lambda **kw: sent.append((kw["event"], kw["recipient"].pk)))
    project = with_stage(world, award)
    still_open = HackathonPrizeOutcome.objects.filter(kind="recovery_opened", resolution__isnull=True)

    def listed():
        return next(item for item in payouts.listing(world.event.pk, actor=world.manager)[0] if item["id"] == row["id"])

    moderate(world, project, "triage", triage="ineligible")
    assert still_open.count() == 1 and listed()["state"] == "recovery_open"
    moderate(world, project, "reinstate")
    closed = HackathonPrizeOutcome.objects.get(kind="reinstated")
    assert closed.resolves.payout_id == row["id"] and not still_open.exists()
    assert (listed()["state"], listed()["allowed_actions"]) == ("paid", ["reverse"])
    assert not [item for item in build_prizes_owed(world.space.pk).records if item["event_id"] == world.event.pk]
    assert ("prize_recovery_closed", members[0]) in sent

    moderate(world, project, "triage", triage="ineligible")
    assert still_open.count() == 1  # the debt is real again
    prize_outcomes.resolve_recovery(world.event.pk, still_open.get().pk, actor=world.manager, data=command(
        0, outcome="waived", note="Agreed with the team", happened_on="2026-11-06"))
    # The real port reads a disqualified project as ineligible; this world's port is a table, so say it here.
    disqualified = award.submission_snapshot_id
    world.ports.snaps[disqualified] = replace(world.ports.snaps[disqualified], eligible=False)
    correct_and_publish(world, award, next(pk for pk in world.snapshots if pk != disqualified))
    assert not still_open.exists()  # staff waived it while the team was out: it is not asked for again


def test_a_new_split_is_possible_once_the_money_came_back(world, settings):
    """screens-03-r4 F3: pay the leader everything, take it back, reinstate, then share the prize between two."""
    award, members = winning_award(world)
    project = with_stage(world, award)
    checker = make_staff(world.space, username="fin-split")
    accept_payees(settings, world)
    prize_claims.submit(world.event.pk, award.pk, actor=user(members[0]), data=command(0, **payee(pan="ABCDE1234F")))
    old_share = HackathonPrizeShare.objects.get(award=award)
    claim = HackathonPrizeClaim.objects.get(share=old_share)
    prize_claims.verify(world.event.pk, old_share.pk, actor=checker, data=command(claim.version))
    record(world, award, actor=world.manager)
    rows = [{"member_id": members[0], "amount": "600.00"}, {"member_id": members[1], "amount": "400.00"}]

    def split():
        return prize_shares.record_split(world.event.pk, award.pk, actor=world.manager, data=command(0, shares=rows))

    moderate(world, project, "triage", triage="ineligible")
    with pytest.raises(ProgrammeError):
        split()  # the money is still owed back
    paid_back(world)
    moderate(world, project, "reinstate")
    assert [(row["member_id"], row["amount"]) for row in split()["shares"]] == [
        (members[0], "600.00"), (members[1], "400.00")]  # command responses are in JSON form
    # The paid member's share, and with it the tax number of that payment, is used again.
    assert HackathonPrizeShare.objects.get(award=award, member_id=members[0]).pk == old_share.pk
    assert HackathonPrizeClaim.objects.filter(share=old_share).exclude(pan="").exists()
    for member in members:
        claim_verified(world, settings, award, [member], verifier=checker)
        record(world, award, actor=world.manager, recipient_id=member)
    from apps.events.judging.prize_lineage import standing_payouts
    assert sum(standing_payouts(award).values_list("amount", flat=True)) == Decimal("1000.00")
