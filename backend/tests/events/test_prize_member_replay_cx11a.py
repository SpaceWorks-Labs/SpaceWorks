"""Private claim fingerprints preserve replay without storing payee plaintext."""
import pytest

from apps.encryption import tenant_preparation as finance
from apps.encryption.crypto import is_envelope
from tests.events.prize_world_cx11a_a2 import prize
from tests.events.route_helpers_cx11a_a2 import audits, command, model, participant, send
from tests.events.test_prize_member_preparation_cx11a import DETAILS, PAN, no_custody
from tests.events.test_prize_switch_session_order_cx11a import encrypted_pii, prepared_world
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("changed", ["details", "pan"])
def test_private_claim_payload_mismatch_is_conflict_and_identical_replay_is_unchanged(
        native, changed, settings, encrypted_pii):
    space, _, _, rows = prepared_world(native, encrypted_pii)
    award, share, _ = prize(rows)
    actor, client = rows["membership"].user, participant(rows, native)
    settings.EVENT_PAYOUT_TENANT_POLICIES = {str(space.pk): {"templates": [["IN", "upi", "in_upi", 1]]}}
    encrypted_pii.close()
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk, "award_id": award.pk}
    body = command(0, country="IN", method="upi", details=DETAILS, pan=PAN)
    no_custody(space)

    first = send(client, "member-prize-claim", kwargs, body)
    assert response_pair(first) == (200, None)
    raw = model("HackathonPrizeClaim").objects.filter(share=share).values().get()
    assert all(is_envelope(raw[field]) for field in ("details", "pan"))
    assert raw["version"] == 1
    receipts = model("EventCommandReceipt").objects.filter(event=rows["event"], actor=actor)
    assert receipts.count() == 1
    assert audits(space, actor, "event.prize.claim_submitted").count() == 1
    before = domain_snapshot()
    altered = {**body, changed: {**DETAILS, "upi_id": "different@bank"} if changed == "details" else "ABCDE9999F"}
    with no_domain_writes():
        mismatch = send(client, "member-prize-claim", kwargs, altered)
    assert response_pair(mismatch) == (409, "idempotency_conflict")
    assert model("HackathonPrizeClaim").objects.filter(share=share).values().get() == raw
    assert domain_snapshot() == before
    with no_domain_writes():
        replay = send(client, "member-prize-claim", kwargs, body)
    assert response_pair(replay) == (200, None)
    assert replay.data == first.data
    assert domain_snapshot() == before
    for row in [*receipts.values(), *audits(space, actor, "event.prize.claim_submitted").values()]:
        assert all(secret not in str(row) for secret in (PAN, "winner@bank", "different@bank", "ABCDE9999F"))
    no_custody(space)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events.prize_payouts", "events.prize_claims"])
def test_existing_claim_remove_checks_owner_and_switch_before_any_preparation(native, key, encrypted_pii, monkeypatch):
    space, _, _, rows = prepared_world(native, encrypted_pii)
    award, share, claim = prize(rows, claim=True)
    client = participant(rows, native)
    outsider = member_client(rows["role"].member, native)
    encrypted_pii.close()
    no_custody(space)
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk, "award_id": award.pk}
    preparations, real_prepare = [], finance.prepare_tenant_key

    def observe(*args, **kwargs):
        preparations.append((args, kwargs))
        return real_prepare(*args, **kwargs)

    monkeypatch.setattr(finance, "prepare_tenant_key", observe)
    before = domain_snapshot()
    field, original = disable(space, key)
    for as_client in (client, outsider):
        with no_domain_writes():
            denied = send(as_client, "member-prize-claim-remove", kwargs, command())
        assert response_pair(denied) == (404, "not_found")
        assert preparations == []
        assert domain_snapshot() == before
    restore(space, field, original)
    with no_domain_writes():
        denied = send(outsider, "member-prize-claim-remove", kwargs, command())
    assert response_pair(denied) == (404, "not_found")
    assert preparations == []
    assert domain_snapshot() == before
    restored = send(client, "member-prize-claim-remove", kwargs, command())
    assert response_pair(restored) == (200, None)
    assert restored.data["state"] == "not_given"
    assert len(preparations) == 1
    assert preparations[0] == ((space.pk,), {"create": False})
    assert audits(space, rows["membership"].user, "event.prize.claim_removed").count() == 1
    no_custody(space)
