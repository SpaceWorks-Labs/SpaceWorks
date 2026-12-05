"""Fresh active-person admission travels inside the member claim callback."""
import pytest

from apps.accounts.models import User
from apps.events import services_capabilities
from tests.events.route_helpers_cx11a_a2 import audits, command, model, send
from tests.events.test_prize_member_preparation_cx11a import cold_world, claim_body, no_custody
from tests.events.test_prize_owner_admission_r32_cx11a import block_prize_preparation, seed_key, snapshot
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("existing", [False, True], ids=["no-key", "cold-broker"])
@pytest.mark.parametrize("loss", [{"is_active": False}, {"access_status": "restricted"}])
@pytest.mark.parametrize("operation,replay", [("submit", False), ("submit", True), ("remove", False), ("remove", True)])
def test_account_loss_at_real_member_admission_precedes_key_opening_and_receipt_replay(
        cold_world, native, existing, loss, operation, replay, monkeypatch):
    space, owner, _, rows, award, _ = cold_world
    client = member_client(owner, native)
    kwargs = {"pk": rows["event"].pk, "makerspace_id": space.pk, "award_id": award.pk}
    seed_key(space, existing)
    body = claim_body() if operation == "submit" else command(1)
    if operation == "remove":
        assert response_pair(send(client, "member-prize-claim", kwargs, claim_body())) == (200, None)
    route = "member-prize-claim" + ("-remove" if operation == "remove" else "")
    first = send(client, route, kwargs, body) if replay else None
    if replay:
        assert response_pair(first) == (200, None)
    action = "event.prize.claim_" + ("submitted" if operation == "submit" else "removed")
    count = audits(space, owner, action).count()
    original, frozen, attempts = services_capabilities.admit_capabilities, [], []

    def lose_account(target, key, **options):
        if key != "judging.prize_claims._member_mutation" or frozen:
            return original(target, key, **options)
        User.objects.filter(pk=owner.pk).update(**loss)
        frozen.append(snapshot(space))
        with monkeypatch.context() as blocked:
            calls = block_prize_preparation(blocked)
            attempts.append(calls)
            with no_writes(http=True):
                return original(target, key, **options)

    with monkeypatch.context() as timing:
        timing.setattr(services_capabilities, "admit_capabilities", lose_account)
        denied = send(client, route, kwargs, body)
    assert response_pair(denied) == (403, "permission_denied")
    assert attempts == [[]] and len(frozen) == 1 and snapshot(space) == frozen[0]
    no_custody(space)
    User.objects.filter(pk=owner.pk).update(is_active=True, access_status="active")
    restored = send(client, route, kwargs, body)
    assert response_pair(restored) == (200, None)
    if replay:
        assert restored.data == first.data
    assert audits(space, owner, action).count() == count + int(not replay)
    assert model("EventCommandReceipt").objects.filter(event=rows["event"], actor=owner).count() == (
        2 if operation == "remove" else 1)
    kept = snapshot(space)
    with no_writes(http=True):
        again = send(client, route, kwargs, body)
    assert response_pair(again) == (200, None) and again.data == restored.data
    assert snapshot(space) == kept
    no_custody(space)
