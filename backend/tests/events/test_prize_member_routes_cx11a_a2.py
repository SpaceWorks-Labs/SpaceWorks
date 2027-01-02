"""A2 winner ownership, split responses and encrypted payee details."""
from decimal import Decimal

import pytest

from tests.events.checkin_helpers import make_member
from tests.events.prize_world_cx11a_a2 import prize
from tests.events.route_helpers_cx11a_a2 import (
    audits, command, cycle, judging_switches, model, participant,
)
from tests.events.test_prize_switch_session_order_cx11a import encrypted_pii, prepared_world
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", ["prize-split", "prize-share-confirm", "prize-share-decline",
                                      "prize-claim", "prize-claim-remove"])
def test_winner_commands_keep_owned_share_claim_and_safe_audit(operation, native, settings, encrypted_pii):
    space, _, _, rows = prepared_world(native, encrypted_pii)
    award, share, claim = prize(rows, claim=operation == "prize-claim-remove",
        proposed=operation in ("prize-share-confirm", "prize-share-decline"))
    actor = rows["membership"].user
    client = participant(rows, native)
    foreign = member_client(make_member(space, username="a2-prize-outsider"), native)
    settings.EVENT_PAYOUT_TENANT_POLICIES = {str(space.pk): {"templates": [["IN", "upi", "in_upi", 1]]}}
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk}
    body = command()
    if operation.startswith("prize-share"):
        kwargs["share_id"] = share.pk
        action = "share_confirmed" if operation.endswith("confirm") else "share_declined"
    else:
        kwargs["award_id"] = award.pk
        if operation == "prize-split":
            body.update(shares=[{"member_id": actor.pk, "amount": "10.00"}])
            action = "split_proposed"
        elif operation == "prize-claim":
            body = command(0, country="IN", method="upi", pan="ABCDE1234F",
                details={"holder_name": "A2 winner", "upi_id": "winner@bank"})
            action = "claim_submitted"
        else:
            action = "claim_removed"

    def inspect(response):
        assert audits(space, actor, "event.prize." + action).count() == 1
        log = audits(space, actor, "event.prize." + action).get()
        assert "winner@bank" not in str(log.meta)
        assert "ABCDE1234F" not in str(log.meta)
        saved = model("HackathonPrizeShare").objects.get(award=award, member=actor)
        assert (saved.amount, saved.state) == (Decimal("10"),
            "declined" if operation.endswith("decline") else "confirmed")
        if operation in ("prize-claim", "prize-claim-remove"):
            from apps.events.judging.prize_reads import owner_award_read
            with owner_award_read(rows["event"], actor=actor, award=award):
                stored = model("HackathonPrizeClaim").objects.get(share=saved)
                if operation == "prize-claim":
                    assert (stored.pan, stored.country, stored.method) == ("ABCDE1234F", "IN", "upi")
                    assert response.data["state"] == "submitted"
                    assert "winner@bank" not in str(response.data)
                else:
                    assert (stored.pan, stored.details, response.data["state"]) == ("", "", "not_given")
                    assert stored.cleared_at is not None

    cycle(space, client, foreign, "member-" + operation, kwargs, body, inspect,
          foreign_pair=(404, "not_found"), switches=judging_switches(
              "events.prize_claims", "events.prize_payouts", "events.hackathons", concealed=True))


@pytest.mark.parametrize("native", [False, True])
def test_my_prizes_is_an_owner_projection_hidden_off_and_restored_without_writes(native, encrypted_pii):
    space, _, _, rows = prepared_world(native, encrypted_pii)
    award, share, _ = prize(rows)
    client = participant(rows, native)
    foreign = member_client(make_member(space, username="a2-my-prizes-outsider"), native)
    def inspect(response):
        assert response.data["count"] == 1
        assert [(row["award_id"], row["my_share"]["id"], row["my_share"]["member_id"])
                for row in response.data["results"]] == [(award.pk, share.pk, share.member_id)]
    def outsider(response, enabled, refusal):
        # 486: an account utility reveals only the caller's own prizes (empty).
        assert response_pair(response) == (200, None)
        assert (response.data["count"], response.data["results"]) == (0, [])
    from tests.modules.switch_gap_helpers_cx11a import restore
    from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
    from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot
    from tests.events.route_helpers_cx11a_a2 import send
    kwargs = {"makerspace_id": space.pk}
    kept = domain_snapshot()
    for key in ("events", "events.prize_claims", "events.prize_payouts", "events.hackathons"):
        with no_domain_writes():
            on = send(client, "member-my-prizes", kwargs, method="get")
        assert response_pair(on) == (200, None)
        inspect(on)
        with no_domain_writes():
            outsider(send(foreign, "member-my-prizes", kwargs, method="get"), True, None)
        field, original = disable(space, key)
        with no_domain_writes():
            off = send(client, "member-my-prizes", kwargs, method="get")
        assert response_pair(off) == (200, None)
        assert (off.data["count"], off.data["results"]) == (0, [])
        with no_domain_writes():
            outsider(send(foreign, "member-my-prizes", kwargs, method="get"), False, None)
        assert domain_snapshot() == kept
        restore(space, field, original)
        with no_domain_writes():
            restored = send(client, "member-my-prizes", kwargs, method="get")
        assert response_pair(restored) == (200, None)
        inspect(restored)
        with no_domain_writes():
            outsider(send(foreign, "member-my-prizes", kwargs, method="get"), True, None)
        assert domain_snapshot() == kept
