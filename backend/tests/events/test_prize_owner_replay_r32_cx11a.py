"""Saved split/share receipts never substitute for current ownership."""
import pytest

from django.db import transaction
from django.utils import timezone
from apps.events.hackathons.team_lifecycle import transfer_leadership
from apps.encryption import preparation
from apps.events.judging.prize_shares import record_split
from tests.accounts.account_factories import make_staff
from tests.events.route_helpers_cx11a_a2 import audits, command, model, send
from tests.events.test_prize_member_preparation_cx11a import cold_world, no_custody
from tests.events.test_prize_owner_admission_r32_cx11a import block_prize_preparation, snapshot
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("accept", [False, True])
def test_share_receipt_refuses_after_real_staff_split_replacement(cold_world, native, accept, monkeypatch):
    space, owner, _, rows, award, share = cold_world
    staff = make_staff(space, username="r32-split-recorder", access_status="active")
    client = member_client(owner, native)
    model("HackathonPrizeShare").objects.filter(pk=share.pk).update(state="proposed")
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk, "share_id": share.pk}
    route, body = "member-prize-share-" + ("confirm" if accept else "decline"), command()
    first = send(client, route, kwargs, body)
    assert response_pair(first) == (200, None)
    action = "share_confirmed" if accept else "share_declined"
    assert audits(space, owner, "event.prize." + action).count() == 1
    record_split(rows["event"].pk, award.pk, actor=staff,
                 data=command(shares=[{"member_id": owner.pk, "amount": "10.00"}]))
    assert not model("HackathonPrizeShare").objects.filter(pk=share.pk).exists()
    replacement = model("HackathonPrizeShare").objects.get(award=award, member=owner)
    assert (replacement.state, replacement.proposed_by_id) == ("confirmed", staff.pk)
    assert audits(space, staff, "event.prize.split_recorded").count() == 1
    kept = snapshot(space)
    with monkeypatch.context() as blocked:
        calls = block_prize_preparation(blocked)
        with no_writes(http=True):
            stale = send(client, route, kwargs, body)
        assert response_pair(stale) == (404, "not_found")
        assert calls == [] and snapshot(space) == kept
    no_custody(space)
    # The owner can still act on the currently addressed share, exactly once.
    model("HackathonPrizeShare").objects.filter(pk=replacement.pk).update(state="proposed")
    kwargs["share_id"] = replacement.pk
    fresh_body = command()
    restored = send(client, route, kwargs, fresh_body)
    assert response_pair(restored) == (200, None)
    assert audits(space, owner, "event.prize." + action).count() == 2
    assert model("EventCommandReceipt").objects.filter(event=rows["event"]).count() == 3
    kept = snapshot(space)
    with no_writes(http=True):
        replay = send(client, route, kwargs, fresh_body)
    assert response_pair(replay) == (200, None) and replay.data == restored.data
    assert snapshot(space) == kept


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("standing", [False, True], ids=["unpublished-award", "standing-nonleader"])
def test_split_receipt_rechecks_sealed_winner_and_current_leadership(cold_world, native, standing, monkeypatch):
    space, owner, other, rows, award, _ = cold_world
    client = member_client(owner, native)
    team = rows["snapshot"].submission.team
    with transaction.atomic():
        application = model("HackathonApplication").objects.create(event=rows["event"], member=other)
        model("HackathonTeamMember").objects.create(event=rows["event"], team=team, member=other,
            application=application, creator=owner, state="active")
    # Seal both winners in a NEW snapshot and publish a new immutable award.
    with preparation.prepare_tenants([space.pk]):
        sealed = model("SubmissionSnapshot").objects.create(submission=rows["snapshot"].submission,
            sequence=2, submitted_by=owner, sealed_member_ids=[owner.pk, other.pk],
            project={"title": "Two sealed winners"}, content_sha256="b" * 64)
    result = model("EventResultRevision").objects.create(event=rows["event"], version=2,
        algorithm_version="r32", aggregates={}, content_sha256="e" * 64,
        created_by=owner, finalized_at=timezone.now())
    award = model("EventAward").objects.create(result=result, prize=rows["prize"],
        prize_name=rows["prize"].name, submission_snapshot=sealed, rank=1)
    announced = model("ResultAnnouncement").objects.create(event=rows["event"], result=result,
        published_by=owner, published_at=timezone.now())
    publication = model("ResultPublicationState").objects.get(event=rows["event"])
    publication.current_announcement = announced
    publication.save(update_fields=["current_announcement"])
    body = command(shares=[{"member_id": owner.pk, "amount": "10.00"}])
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk, "award_id": award.pk}
    first = send(client, "member-prize-split", kwargs, body)
    assert response_pair(first) == (200, None)
    if not standing:
        publication.current_announcement = None
        publication.save(update_fields=["current_announcement"])
    transfer_leadership(event_id=rows["event"].pk, team_id=team.pk, actor=owner,
                        data=command(team.version, new_leader_id=other.pk))
    team.refresh_from_db()
    assert team.leader_id == other.pk
    kept = snapshot(space)
    with monkeypatch.context() as blocked:
        calls = block_prize_preparation(blocked)
        with no_writes(http=True):
            stale = send(client, "member-prize-split", kwargs, body)
        assert response_pair(stale) == ((403, "leader_required") if standing else (404, "not_found"))
        assert calls == [] and snapshot(space) == kept
    transfer_leadership(event_id=rows["event"].pk, team_id=team.pk, actor=other,
                        data=command(team.version, new_leader_id=owner.pk))
    team.refresh_from_db()
    assert team.leader_id == owner.pk
    publication.current_announcement = announced
    publication.save(update_fields=["current_announcement"])
    kept = snapshot(space)
    with no_writes(http=True):
        restored = send(client, "member-prize-split", kwargs, body)
    assert response_pair(restored) == (200, None) and restored.data == first.data
    assert audits(space, owner, "event.prize.split_proposed").count() == 1
    assert model("EventCommandReceipt").objects.filter(event=rows["event"], actor=owner,
        operation_uuid=body["operation_id"]).count() == 1
    assert snapshot(space) == kept
