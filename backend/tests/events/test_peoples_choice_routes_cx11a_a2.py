"""A2 ballots, publication and ledger payouts are independent of judged awards."""
from datetime import timedelta
from decimal import Decimal
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from tests.events.test_gallery_routes_cx11a_a2 import gallery
from tests.events.ticketing_helpers import account
from tests.events.route_helpers_cx11a_a2 import (
    audits, command, cycle, judging_switches, missing_event, model, staff_world,
)
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def pc_world(native, *, closed=False, published=False):
    space, client, foreign, rows = staff_world(native)
    _, entry, _, _ = gallery(rows)
    event, actor = rows["event"], rows["role"].member
    prize = rows["prize"]
    prize.amount_per_winner = Decimal("10")
    prize.save(update_fields=["amount_per_winner"])
    config = model("PeoplesChoiceConfig").objects.create(event=event, enabled=True, prize=prize,
        audience="members", opens_at=timezone.now() - timedelta(days=1),
        closes_at=timezone.now() + timedelta(hours=-1 if closed else 1))
    # This person has no membership, staff grant, application or team in the host.
    # 486 / #181 S3: a signed-in person may vote in a members-audience public poll.
    voter = account("a2-public-voter")
    vote = model("PeoplesChoiceVote").objects.create(event=event, voter=voter, team=rows["team"])
    standing = None
    if published:
        result = model("PeoplesChoiceResult").objects.create(event=event, prize=prize, prize_name=prize.name,
            total_votes=1, published_at=timezone.now(), published_by=actor)
        standing = model("PeoplesChoiceStanding").objects.create(result=result,
            submission_snapshot=rows["snapshot"], votes=1, rank=1, winner=True)
    return space, client, foreign, rows, config, vote, entry, standing


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", ["publish", "vote-void", "payouts:get", "payouts:post"])
def test_staff_choice_commands_keep_ballot_result_and_expense(operation, native):
    space, client, foreign, rows, config, vote, _, standing = pc_world(native,
        closed=operation == "publish", published=operation.startswith("payouts"))
    actor, event = rows["role"].member, rows["event"]
    name, _, verb = operation.partition(":")
    route = "admin-peoples-choice-" + ("vote-void" if name == "vote-void" else name)
    kwargs, body = {"pk": event.pk}, command()
    method, status = verb or "post", 201 if operation == "payouts:post" else 200
    if name == "vote-void":
        kwargs["handle"] = vote.handle
        body["reason"] = "A2 reviewed duplicate identity"
    elif operation == "payouts:post":
        body = command(0, standing_id=standing.pk, method="bank_transfer", reference="A2 choice payout",
            paid_on=timezone.localdate().isoformat(), tds_amount="0")

    def inspect(response):
        if name == "publish":
            result = model("PeoplesChoiceResult").objects.get(event=event)
            assert (result.total_votes, result.published_by_id) == (1, actor.pk)
            assert list(result.standings.values_list("submission_snapshot_id", "votes", "rank", "winner")) == [
                (rows["snapshot"].pk, 1, 1, True)]
            assert (response.data["published"], response.data["total_votes"]) == (True, 1)
            assert audits(space, actor, "event.peoples_choice.published").count() == 1
        elif name == "vote-void":
            vote.refresh_from_db()
            assert (vote.version, vote.voided_by_id, vote.void_reason.body) == (
                2, actor.pk, "A2 reviewed duplicate identity")
            assert vote.voided_at is not None
            assert (str(response.data["handle"]), response.data["voided"]) == (str(vote.handle), True)
            assert audits(space, actor, "event.peoples_choice.vote_voided").count() == 1
        elif operation == "payouts:get":
            if native:
                assert response.data["code"] == "full_session_required"
            else:
                assert [(row["id"], row["paid"]) for row in response.data["winners"]] == [(standing.pk, False)]
        else:
            payout = model("HackathonPrizePayout").objects.get(pk=response.data["id"])
            assert (payout.award_id, payout.peoples_choice_standing_id, payout.recipient_id,
                payout.amount, payout.tds_amount, payout.net_amount) == (
                None, standing.pk, rows["membership"].user_id, Decimal("10"), Decimal("0"), Decimal("10"))
            assert (payout.ledger_entry.amount, payout.ledger_entry.domain, payout.ledger_entry.category) == (
                Decimal("10"), "events", "prize")
            assert audits(space, actor, "event.prize.payout_recorded").count() == 1

    switches = judging_switches("events.peoples_choice", "events.project_gallery", "events.hackathons",
        *(["events.prize_payouts"] if name == "payouts" else []), concealed=name == "payouts")
    if operation == "payouts:get" and native:
        # 224c: native payee-money reads keep full-session refusal in every state.
        from tests.modules.switch_gap_helpers_cx11a import http_cycle
        http_cycle(space, client, switches[0][0], "events-programme-" + route, kwargs,
            on=(403, "full_session_required"), off=(403, "full_session_required"),
            foreign=foreign, foreign_pair=(403, "permission_denied"), inspect=inspect,
            extra_switches=tuple((key, (403, "full_session_required")) for key, _ in switches[1:]))
    else:
        cycle(space, client, foreign, route, kwargs, body, inspect, method=method, status=status,
              switches=switches, missing_kwargs=missing_event(kwargs))


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", ["ballot", "vote", "public"])
def test_choice_member_and_public_consumers_allow_no_host_standing_and_hide_off(operation, native):
    space, _, _, rows, _, _, entry, _ = pc_world(native)
    # An unrelated person has no ballot yet and is allowed to vote, without
    # tenant membership. Keep that decided contract explicit (486 / #181 S3).
    voter = account("a2-new-unaffiliated-voter")
    client = member_client(voter, native)
    foreign = APIClient()
    event = rows["event"]
    kwargs = {"makerspace_id": space.pk, "pk": event.pk}
    body, method = command(0, entry_public_id=str(entry.public_id)), "post"
    route = "member-peoples-choice-vote" if operation == "vote" else "member-peoples-choice"
    if operation != "vote":
        body, method = {}, "get"
    if operation == "public":
        route, kwargs = "public-peoples-choice", {"public_token": event.public_token}

    def inspect(response):
        assert response.data["event_id"] == event.pk
        if operation == "public":
            assert (response.data["state"], response.data["award"]) == ("open", None)
        elif operation == "ballot":
            assert (response.data["can_vote"], response.data["entry_public_id"],
                response.data["own_entry_public_ids"], response.data["version"]) == (True, None, [], 0)
        else:
            saved = model("PeoplesChoiceVote").objects.get(event=event, voter=voter)
            assert (saved.team_id, saved.version, str(response.data["entry_public_id"])) == (
                rows["team"].pk, 1, str(entry.public_id))
            log = audits(space, voter, "event.peoples_choice.ballot_cast").get()
            assert log.meta == {"event_id": event.pk, "changed": False}

    def outsider(response, enabled, refusal):
        assert response_pair(response) == ((200, None) if enabled else refusal)
        if enabled:
            inspect(response)

    cycle(space, client, foreign, route, kwargs, body, inspect, method=method,
          foreign_pair=(401, "not_authenticated"), outsider_inspect=outsider if operation == "public" else None,
          switches=judging_switches("events.peoples_choice", "events.project_gallery", "events.hackathons",
                                   concealed=True))
