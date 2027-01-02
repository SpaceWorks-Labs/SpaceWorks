"""R19: real browser/native owner refusal precedes cold preparation (481/520)."""
import pytest

from apps.encryption import preparation, tenant_preparation
from apps.events.judging import ports
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events.credentials.models import EventCredentialCommand, EventRegistrationCredential
from tests.events.preparation_helpers_r18_cx11a import block_all_preparation
from tests.events.route_helpers_cx11a_a2 import audits, command, model, send
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.events.test_prize_member_preparation_cx11a import cold_world, no_custody
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def snapshot(space):
    return (retained(space), tuple(list(cls.objects.order_by("pk").values()) for cls in
            (EventCredentialCommand, EventRegistrationCredential)))


def block_prize_preparation(monkeypatch):
    calls = block_all_preparation(monkeypatch)
    def forbidden(*args, **kwargs):
        calls.append("finance-key-or-private-projection")
        raise AssertionError("Refused owner must not open keys or project private snapshots")
    monkeypatch.setattr(tenant_preparation, "prepare_tenant_key", forbidden)
    real = ports.runtime()
    class MetadataOnly:
        snapshot = staticmethod(forbidden)
        def __getattr__(self, name):
            return getattr(real, name)
    monkeypatch.setattr(ports, "_installed", MetadataOnly())
    return calls


def seed_key(space, existing):
    if existing:
        with preparation.prepare_tenants([space.pk]):
            pass
    assert MakerspaceEncryptionKey.objects.filter(makerspace=space).count() == int(existing)
    no_custody(space)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("existing", [False, True], ids=["no-key", "cold-broker"])
@pytest.mark.parametrize("operation", ["prize-split", "prize-share-confirm", "prize-share-decline"])
@pytest.mark.parametrize("target", ["outsider", "missing", "unpublished"])
@pytest.mark.parametrize("key", [None, "events", "events.prize_payouts", "events.prize_claims"])
def test_prize_owner_refusal_never_prepares_projects_or_writes(
        cold_world, native, existing, operation, target, key, monkeypatch):
    space, owner, outsider, rows, award, share = cold_world
    client = member_client(outsider if target == "outsider" else owner, native)
    seed_key(space, existing)
    is_split = operation == "prize-split"
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk,
              "award_id" if is_split else "share_id": award.pk if is_split else share.pk}
    if target == "missing":
        kwargs["award_id" if is_split else "share_id"] += 999999
    if target == "unpublished":
        if is_split:
            model("ResultPublicationState").objects.filter(event=rows["event"]).update(current_announcement=None)
        else:
            # A share's standing is its current ownership, independent of publication.
            model("HackathonPrizeShare").objects.filter(pk=share.pk).update(member=outsider)
    body = command(shares=[{"member_id": owner.pk, "amount": "10.00"}]) if is_split else command()
    switched = disable(space, key) if key else None
    before = snapshot(space)
    try:
        with monkeypatch.context() as blocked:
            calls = block_prize_preparation(blocked)
            with no_writes(http=True):
                denied = send(client, "member-" + operation, kwargs, body)
            assert response_pair(denied) == (404, "not_found")
            assert calls == []
            assert snapshot(space) == before
            no_custody(space)
    finally:
        if switched:
            restore(space, *switched)
    assert snapshot(space) == before


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", ["prize-split", "prize-share-confirm", "prize-share-decline"])
@pytest.mark.parametrize("key", ["events", "events.prize_payouts", "events.prize_claims"])
def test_owned_prize_switch_refusal_restores_exactly_one_effect(cold_world, native, operation, key, monkeypatch):
    space, owner, _, rows, award, share = cold_world
    client = member_client(owner, native)
    model("HackathonPrizeShare").objects.filter(pk=share.pk).update(state="proposed")
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk,
              "award_id" if operation == "prize-split" else "share_id":
              award.pk if operation == "prize-split" else share.pk}
    body = command(shares=[{"member_id": owner.pk, "amount": "10.00"}]) if operation == "prize-split" else command()
    field, original = disable(space, key)
    before = snapshot(space)
    with monkeypatch.context() as blocked:
        calls = block_prize_preparation(blocked)
        with no_writes(http=True):
            refused = send(client, "member-" + operation, kwargs, body)
        assert response_pair(refused) == (404, "not_found")
        assert calls == [] and snapshot(space) == before
    restore(space, field, original)
    first = send(client, "member-" + operation, kwargs, body)
    assert response_pair(first) == (200, None)
    action = {"prize-split": "split_proposed", "prize-share-confirm": "share_confirmed",
              "prize-share-decline": "share_declined"}[operation]
    assert audits(space, owner, "event.prize." + action).count() == 1
    assert model("EventCommandReceipt").objects.filter(event=rows["event"], actor=owner).count() == 1
    assert list(model("HackathonPrizeShare").objects.filter(award=award).values_list("member_id", "state")) == [
        (owner.pk, "declined" if operation.endswith("decline") else "confirmed")]
    kept = snapshot(space)
    with no_writes(http=True):
        replay = send(client, "member-" + operation, kwargs, body)
    assert response_pair(replay) == (200, None) and replay.data == first.data
    assert snapshot(space) == kept
    no_custody(space)


@pytest.mark.parametrize("native", [False, True])
def test_locked_share_admission_rechecks_owner_before_returning_a_saved_receipt(cold_world, native, monkeypatch):
    from django.db import connection
    from apps.events import services_capabilities
    space, owner, outsider, rows, _, share = cold_world
    client = member_client(owner, native)
    model("HackathonPrizeShare").objects.filter(pk=share.pk).update(state="proposed")
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk, "share_id": share.pk}
    body = command()
    first = send(client, "member-prize-share-confirm", kwargs, body)
    assert response_pair(first) == (200, None)
    before, repeats = snapshot(space), []
    original = services_capabilities.admit_capabilities

    def lose_owner_at_locked_admission(target, key, **options):
        if key == "judging.prize_shares.respond" and connection.in_atomic_block:
            repeats.append(True)
            model("HackathonPrizeShare").objects.filter(pk=share.pk).update(member=outsider)
            with no_writes():
                return original(target, key, **options)
        return original(target, key, **options)

    with monkeypatch.context() as timing:
        timing.setattr(services_capabilities, "admit_capabilities", lose_owner_at_locked_admission)
        refused = send(client, "member-prize-share-confirm", kwargs, body)
    assert response_pair(refused) == (404, "not_found")
    assert repeats == [True] and snapshot(space) == before
    # The injected change rolled back with the refused command, leaving the real owner intact.
    with no_writes(http=True):
        restored = send(client, "member-prize-share-confirm", kwargs, body)
    assert response_pair(restored) == (200, None) and restored.data == first.data
    assert audits(space, owner, "event.prize.share_confirmed").count() == 1
    assert snapshot(space) == before
