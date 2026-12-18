"""R20: finance claims resolve live subjects before any independent custody."""
import pytest

from tests.accounts.account_factories import make_staff
from tests.events.route_helpers_cx11a_a2 import audits, command, model, send
from tests.events.test_prize_member_preparation_cx11a import cold_world, claim_body, no_custody
from tests.events.test_prize_owner_admission_r32_cx11a import block_prize_preparation, seed_key, snapshot
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("existing", [False, True], ids=["no-key", "cold-broker"])
@pytest.mark.parametrize("operation", ["verify", "reveal"])
@pytest.mark.parametrize("target", ["missing-share", "missing-claim"])
def test_missing_claim_subject_precedes_every_finance_preparation_and_restores(
        cold_world, native, existing, operation, target, monkeypatch):
    space, owner, _, rows, award, share = cold_world
    actor = make_staff(space, username="r33-recorder", access_status="active")
    client = client_for(actor, space, native)
    seed_key(space, existing)
    kwargs = {"pk": rows["event"].pk, "share_id": share.pk + (999999 if target == "missing-share" else 0)}
    body = command(1, **({"reason_code": "pay_winner"} if operation == "reveal" else {}))
    before = snapshot(space)
    with monkeypatch.context() as blocked:
        calls = block_prize_preparation(blocked)
        with no_writes(http=True):
            denied = send(client, "admin-prize-claim-" + operation, kwargs, body)
        expected = (403, "full_session_required") if native and operation == "reveal" else (404, "not_found")
        assert response_pair(denied) == expected
        assert calls == [] and snapshot(space) == before
        no_custody(space)
    submitted = send(member_client(owner, False), "member-prize-claim",
        {"pk": rows["event"].pk, "makerspace_id": space.pk, "award_id": award.pk}, claim_body())
    assert response_pair(submitted) == (200, None)
    kwargs["share_id"] = share.pk
    if native and operation == "reveal":
        client = client_for(actor, space, False)  # Only a full, reauthenticated session can release values.
    first = send(client, "admin-prize-claim-" + operation, kwargs, body)
    assert response_pair(first) == (200, None)
    action = "event.prize.claim_" + ("verified" if operation == "verify" else "revealed")
    assert audits(space, actor, action).count() == 1
    receipts = model("EventCommandReceipt").objects.filter(event=rows["event"], actor=actor)
    assert receipts.count() == 1
    receipt = receipts.get(operation_uuid=body["operation_id"])
    kept = snapshot(space)
    if operation == "verify":
        with no_writes(http=True):
            replay = send(client, "admin-prize-claim-verify", kwargs, body)
        assert response_pair(replay) == (200, None) and replay.data == first.data
        assert snapshot(space) == kept
    else:
        claim = model("HackathonPrizeClaim").objects.get(share=share)
        again = send(client, "admin-prize-claim-reveal", kwargs, body)
        assert response_pair(again) == (200, None) and again.data == first.data
        assert audits(space, actor, action).count() == 2
        assert list(receipts.values_list("pk", "response_reference")) == [(receipt.pk, {"claim_id": claim.pk})]
    no_custody(space)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("loss", ["unsubmitted", "cleared"])
def test_verify_saved_receipt_rechecks_current_claim_metadata_before_cold_keys(
        cold_world, native, loss, monkeypatch):
    space, owner, _, rows, award, share = cold_world
    submitted = send(member_client(owner, native), "member-prize-claim",
        {"pk": rows["event"].pk, "makerspace_id": space.pk, "award_id": award.pk}, claim_body())
    assert response_pair(submitted) == (200, None)
    actor = make_staff(space, username="r33-replay-recorder", access_status="active")
    client, body = client_for(actor, space, native), command(1)
    kwargs = {"pk": rows["event"].pk, "share_id": share.pk}
    first = send(client, "admin-prize-claim-verify", kwargs, body)
    assert response_pair(first) == (200, None)
    claim = model("HackathonPrizeClaim").objects.get(share=share)
    from django.utils import timezone
    field, value = ("submitted_at", None) if loss == "unsubmitted" else ("cleared_at", timezone.now())
    original = getattr(claim, field)
    type(claim).objects.filter(pk=claim.pk).update(**{field: value})
    before = snapshot(space)
    with monkeypatch.context() as blocked:
        calls = block_prize_preparation(blocked)
        with no_writes(http=True):
            denied = send(client, "admin-prize-claim-verify", kwargs, body)
        assert response_pair(denied) == (404, "not_found")
        assert calls == [] and snapshot(space) == before
    type(claim).objects.filter(pk=claim.pk).update(**{field: original})
    kept = snapshot(space)
    with no_writes(http=True):
        restored = send(client, "admin-prize-claim-verify", kwargs, body)
    assert response_pair(restored) == (200, None) and restored.data == first.data
    assert snapshot(space) == kept
    assert audits(space, actor, "event.prize.claim_verified").count() == 1
    assert model("EventCommandReceipt").objects.filter(event=rows["event"], actor=actor).count() == 1


def test_reveal_still_requires_recent_server_reauthentication(cold_world, monkeypatch):
    from apps.accounts.models_reauthentication import ReauthenticationSession
    space, _, _, rows, _, share = cold_world
    actor = make_staff(space, username="r33-unverified-recorder", access_status="active")
    client = client_for(actor, space, False)
    ReauthenticationSession.objects.filter(user=actor).delete()
    before = snapshot(space)
    with monkeypatch.context() as blocked:
        calls = block_prize_preparation(blocked)
        with no_writes(http=True):
            denied = send(client, "admin-prize-claim-reveal", {"pk": rows["event"].pk, "share_id": share.pk},
                          command(1, reason_code="pay_winner"))
        assert response_pair(denied) == (403, "recent_reauth_required")
        assert calls == [] and snapshot(space) == before


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_locked_finance_admission_rechecks_claim_before_saved_receipt(cold_world, native, monkeypatch):
    from django.db import connection
    from apps.events import services_capabilities
    space, owner, _, rows, award, share = cold_world
    submitted = send(member_client(owner, native), "member-prize-claim",
        {"pk": rows["event"].pk, "makerspace_id": space.pk, "award_id": award.pk}, claim_body())
    assert response_pair(submitted) == (200, None)
    actor = make_staff(space, username="r33-locked-recorder", access_status="active")
    client, body = client_for(actor, space, native), command(1)
    kwargs = {"pk": rows["event"].pk, "share_id": share.pk}
    first = send(client, "admin-prize-claim-verify", kwargs, body)
    assert response_pair(first) == (200, None)
    before, repeated = snapshot(space), []
    original = services_capabilities.admit_capabilities

    def lose_claim_at_locked_admission(target, key, **options):
        if key == "judging.prize_claims._finance_mutation" and connection.in_atomic_block:
            repeated.append(True)
            model("HackathonPrizeClaim").objects.filter(event=rows["event"], share=share).update(submitted_at=None)
            with no_writes():
                return original(target, key, **options)
        return original(target, key, **options)

    with monkeypatch.context() as timing:
        timing.setattr(services_capabilities, "admit_capabilities", lose_claim_at_locked_admission)
        denied = send(client, "admin-prize-claim-verify", kwargs, body)
    assert response_pair(denied) == (404, "not_found")
    assert repeated == [True] and snapshot(space) == before
    with no_writes(http=True):
        restored = send(client, "admin-prize-claim-verify", kwargs, body)
    assert response_pair(restored) == (200, None) and restored.data == first.data
    assert snapshot(space) == before and audits(space, actor, "event.prize.claim_verified").count() == 1
