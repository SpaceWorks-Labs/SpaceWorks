"""Member standing is metadata-only, even with unpublished results or a cold broker."""
import pytest

from apps.encryption import preparation as pii, services, tenant_preparation as finance
from apps.encryption.cache import dek_cache
from apps.encryption.crypto import is_envelope
from apps.events.credentials import preparation as credentials
from tests.events.prize_world_cx11a_a2 import prize
from tests.events.route_helpers_cx11a_a2 import command, model, participant, send
from tests.events.test_prize_member_preparation_cx11a import (
    DETAILS, PAN, cold_world, no_custody,  # noqa: F401
)
from tests.events.test_prize_switch_session_order_cx11a import encrypted_pii, prepared_world  # noqa: F401
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("publication", ["absent", "withdrawn"])
@pytest.mark.parametrize("key", [None, "events.prize_claims", "events.prize_payouts"])
@pytest.mark.parametrize("route", ["member-prize-claim", "member-prize-claim-remove"])
@pytest.mark.parametrize("target", ["nonowner", "missing_award"])
def test_unpublished_member_targets_are_concealed_before_preparation(
        cold_world, native, publication, key, route, target, monkeypatch):
    space, member, outsider, rows, award, _ = cold_world
    state = model("ResultPublicationState").objects.filter(event=rows["event"])
    if publication == "absent":
        state.delete()
    else:
        state.update(current_announcement=None)
    client = member_client(outsider if target == "nonowner" else member, native)
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk,
              "award_id": award.pk if target == "nonowner" else award.pk + 999999}
    body = command(0, country="IN", method="upi", details=DETAILS, pan=PAN) if route.endswith("claim") else command()
    calls = []

    def forbidden(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("Unpublished member targets must not prepare keys")

    monkeypatch.setattr(finance, "prepare_tenant_key", forbidden)
    monkeypatch.setattr(pii, "prepare_tenants", forbidden)
    monkeypatch.setattr(credentials, "prepare_event_credentials", forbidden)
    before = domain_snapshot()
    switched = disable(space, key) if key else None
    try:
        with no_domain_writes():
            denied = send(client, route, kwargs, body)
        assert response_pair(denied) == (404, "not_found")
        assert calls == []
        assert domain_snapshot() == before
    finally:
        if switched:
            restore(space, *switched)
    with no_domain_writes():
        restored = send(client, route, kwargs, body)
    assert response_pair(restored) == (404, "not_found")
    assert calls == []
    assert domain_snapshot() == before
    no_custody(space)


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events.prize_claims", "events.prize_payouts"])
@pytest.mark.parametrize("route,existing", [
    ("member-prize-claim", False), ("member-prize-claim-remove", True),
    ("member-prize-claim-remove", False),
])
def test_encrypted_owner_gate_and_missing_claim_never_contact_broker(
        native, key, route, existing, encrypted_pii, monkeypatch, settings):
    space, _, _, rows = prepared_world(native, encrypted_pii)
    award, share, _ = prize(rows, claim=existing)
    client = participant(rows, native)
    settings.EVENT_PAYOUT_TENANT_POLICIES = {str(space.pk): {"templates": [["IN", "upi", "in_upi", 1]]}}
    assert is_envelope(model("SubmissionSnapshot").objects.values_list("project", flat=True).get(pk=rows["snapshot"].pk))
    encrypted_pii.close()
    dek_cache.clear()
    no_custody(space)
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk, "award_id": award.pk}
    body = command(0, country="IN", method="upi", details=DETAILS, pan=PAN) if route.endswith("claim") else command()
    calls = []

    def unavailable(*args, **kwargs):
        calls.append("broker")
        raise TimeoutError("external key broker unavailable")

    def forbidden(*args, **kwargs):
        calls.append("preparation")
        raise AssertionError("Refused command entered preparation")

    before = domain_snapshot()
    switched = disable(space, key)
    with monkeypatch.context() as blocked:
        blocked.setattr(services, "broker_for_backend", unavailable)
        blocked.setattr(finance, "prepare_tenant_key", forbidden)
        blocked.setattr(pii, "prepare_tenants", forbidden)
        blocked.setattr(credentials, "prepare_event_credentials", forbidden)
        with no_domain_writes():
            denied = send(client, route, kwargs, body)
        assert response_pair(denied) == (404, "not_found")
        assert calls == []
        assert domain_snapshot() == before
        restore(space, *switched)
        if route.endswith("remove") and not existing:
            with no_domain_writes():
                missing = send(client, route, kwargs, body)
            assert response_pair(missing) == (404, "not_found")
            assert calls == []
            assert domain_snapshot() == before
    if route.endswith("remove") and not existing:
        created = send(client, "member-prize-claim", kwargs,
                       command(0, country="IN", method="upi", details=DETAILS, pan=PAN))
        assert response_pair(created) == (200, None)
    restored = send(client, route, kwargs, body)
    assert response_pair(restored) == (200, None)
    assert restored.data["state"] == ("not_given" if route.endswith("remove") else "submitted")
    if route.endswith("claim"):
        raw = model("HackathonPrizeClaim").objects.filter(share=share).values("details", "pan").get()
        assert all(is_envelope(value) for value in raw.values())
    no_custody(space)
