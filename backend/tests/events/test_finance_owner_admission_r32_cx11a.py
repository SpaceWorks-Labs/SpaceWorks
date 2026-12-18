"""C-38 finance commands establish live authority before keys and broker access."""
from types import SimpleNamespace

import pytest
from django.http import Http404
from django.utils import timezone

from apps.events.judging import deposits, payouts, peoples_choice_payouts, prize_outcomes, prize_shares
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.events.route_helpers_cx11a_a2 import audits, command, model
from tests.events.test_prize_member_preparation_cx11a import cold_world, no_custody
from tests.events.test_prize_owner_admission_r32_cx11a import block_prize_preparation, seed_key, snapshot
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def finance_call(operation, event_id, award, actor):
    data = command(0)
    if operation == "record_split":
        return prize_shares.record_split(event_id, award.pk, actor=actor,
            data={**data, "shares": [{"member_id": actor.pk, "amount": "10.00"}]})
    if operation == "record_payout":
        return payouts.record_payout(event_id, actor=actor, data={**data, "award_id": award.pk,
            "method": "bank_transfer", "reference": "r32", "paid_on": timezone.localdate().isoformat()})
    if operation == "reverse_payout":
        return payouts.reverse_payout(event_id, 999999, actor=actor, data={**data, "reason": "r32 correction"})
    if operation == "fulfil":
        return prize_outcomes.fulfil(event_id, award.pk, actor=actor, data={**data,
            "method": "handed_over", "happened_on": timezone.localdate().isoformat()})
    if operation == "forfeit":
        return prize_outcomes.forfeit(event_id, award.pk, actor=actor, data={**data, "note": "r32 expired"})
    if operation == "resolve_recovery":
        return prize_outcomes.resolve_recovery(event_id, 999999, actor=actor, data={**data,
            "outcome": "waived", "note": "r32 waiver", "happened_on": timezone.localdate().isoformat()})
    if operation == "choice_payout":
        return peoples_choice_payouts.record_payout(event_id, actor=actor, data={**data, "standing_id": 999999,
            "method": "bank_transfer", "reference": "r32", "paid_on": timezone.localdate().isoformat()})
    assert operation == "settle"
    return deposits.settle(event_id, actor=actor, data=data)


@pytest.mark.parametrize("operation", ["record_split", "record_payout", "reverse_payout", "fulfil", "forfeit",
                                      "resolve_recovery", "choice_payout", "settle"])
@pytest.mark.parametrize("authority", ["outsider", "recorder-missing-object"])
@pytest.mark.parametrize("existing", [False, True], ids=["no-key", "cold-broker"])
@pytest.mark.parametrize("missing", [False, True], ids=["real-event", "missing-event"])
@pytest.mark.parametrize("key", [None, "events", "events.prize_payouts", "events.deposits"])
def test_finance_outsider_never_prepares_or_opens_best_effort_keys(
        cold_world, operation, authority, existing, missing, key, monkeypatch):
    space, _, outsider, rows, award, _ = cold_world
    actor = outsider
    if authority == "recorder-missing-object":
        actor = make_staff(space, username="r32-missing-recorder", access_status="active")
        award = SimpleNamespace(pk=award.pk + 999999)
    seed_key(space, existing)
    switched = disable(space, key) if key else None
    before = snapshot(space)
    try:
        with monkeypatch.context() as blocked:
            calls = block_prize_preparation(blocked)
            with no_writes():
                with pytest.raises(Http404) as denied:
                    finance_call(operation, rows["event"].pk + (999999 if missing else 0), award, actor)
                assert response_pair(workflow_exception_handler(denied.value, {})) == (404, "not_found")
            assert calls == [] and snapshot(space) == before
            no_custody(space)
    finally:
        if switched:
            restore(space, *switched)


def test_cached_recorder_role_is_rechecked_and_restored_split_has_one_effect(cold_world, monkeypatch):
    space, owner, _, rows, award, _ = cold_world
    actor = make_staff(space, username="r32-stale-recorder", role_slug="event_manager", access_status="active")
    assert payouts.may_record(actor, space.pk) is True  # Populate any per-instance RBAC cache.
    membership = MakerspaceMembership.staff_tracks.get(user=actor, makerspace=space)
    type(membership).staff_tracks.filter(pk=membership.pk).update(status="revoked")
    body = command(shares=[{"member_id": owner.pk, "amount": "10.00"}])
    before = snapshot(space)
    with monkeypatch.context() as blocked:
        calls = block_prize_preparation(blocked)
        with no_writes():
            with pytest.raises(Http404) as denied:
                prize_shares.record_split(rows["event"].pk, award.pk, actor=actor, data=body)
            assert response_pair(workflow_exception_handler(denied.value, {})) == (404, "not_found")
        assert calls == [] and snapshot(space) == before
    type(membership).staff_tracks.filter(pk=membership.pk).update(status="active")
    restored = prize_shares.record_split(rows["event"].pk, award.pk, actor=actor, data=body)
    assert restored["award_id"] == award.pk
    assert [(row["member_id"], row["state"]) for row in restored["shares"]] == [(owner.pk, "confirmed")]
    assert audits(space, actor, "event.prize.split_recorded").count() == 1
    assert model("EventCommandReceipt").objects.filter(event=rows["event"], actor=actor).count() == 1
    kept = snapshot(space)
    with no_writes():
        assert prize_shares.record_split(rows["event"].pk, award.pk, actor=actor, data=body) == restored
    assert snapshot(space) == kept
