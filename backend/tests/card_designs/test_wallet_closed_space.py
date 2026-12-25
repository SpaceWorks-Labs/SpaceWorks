"""The wallet sweep across spaces: an archived, paused or frozen one never holds up another (servability-r2 F2)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.card_designs.models import WalletPass
from apps.card_designs.wallet import push, service
from apps.makerspaces import member_card_services as cards
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.models import SourceMigrationGate
from tests.l3_local.helpers import card_space, manager, member

pytestmark = pytest.mark.django_db(transaction=True)


def _pass(slug, *, revoked=False, age=2):
    space = card_space(slug, features=("membership.wallet_passes",))
    staff = manager(space)
    card = cards.issue_card(staff, member(space)[1])
    row = WalletPass.objects.create(makerspace=space, member_card=card, platform="google", serial=slug,
                                    auth_token_digest="x", content_digest="x")
    if revoked:
        cards.revoke_card(staff, card)
    WalletPass.objects.filter(pk=row.pk).update(last_updated_at=timezone.now() - timedelta(days=age))
    return space, row


@pytest.fixture
def sent(monkeypatch):
    """(serial, standing) of every update the provider got; it confirms each one."""
    calls = []
    monkeypatch.setattr("apps.card_designs.wallet.google.push_update",
                        lambda row, content: calls.append((row.serial, content["standing"])) or True)
    return calls


def test_an_archived_space_is_told_once_and_the_other_space_in_the_same_run(sent):
    space, row = _pass("closed-a", age=5)
    _pass("closed-b", revoked=True)
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    sent.clear()
    assert service.sweep_changed() == 2
    assert sorted(sent) == [("closed-a", "revoked"), ("closed-b", "revoked")]
    assert AuditLog.objects.filter(action="wallet_pass.voided", meta__pass_id=row.pk).count() == 1
    assert service.sweep_changed() == 0 and len(sent) == 2
    row.refresh_from_db()
    assert row.voided_at is None
    # Reopened: the same pass is valid again.
    Makerspace.objects.filter(pk=space.pk).update(archived_at=None)
    assert service.sweep_changed() == 1
    assert sent[-1][0] == "closed-a" and sent[-1][1] != "revoked"


def test_the_void_of_an_archived_space_is_retried_until_the_provider_has_it(monkeypatch):
    space, row = _pass("closed-outage")
    Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    tries = []
    monkeypatch.setattr("apps.card_designs.wallet.google.push_update", lambda *_args: bool(tries.append(1)))
    for _ in range(push.MAX_PUSH_ATTEMPTS + 2):
        service.sweep_changed()
    assert len(tries) == push.MAX_PUSH_ATTEMPTS  # then it waits a day
    WalletPass.objects.filter(pk=row.pk).update(last_push_failed_at=timezone.now() - push.RETRY_VOID_EVERY)
    service.sweep_changed()
    assert len(tries) == push.MAX_PUSH_ATTEMPTS + 1


@pytest.mark.parametrize("closed_by", ["paused", "draining"])
def test_a_paused_or_moving_space_waits_and_goes_out_when_it_opens(sent, closed_by):
    space, row = _pass("waits-a", revoked=True, age=5)
    WalletPass.objects.filter(pk=row.pk).update(last_push_failed_at=timezone.now() - timedelta(days=5))
    _pass("waits-b", revoked=True)
    if closed_by == "paused":
        Makerspace.objects.filter(pk=space.pk).update(lifecycle_state="suspended")
    else:
        now = timezone.now()
        SourceMigrationGate.objects.update_or_create(makerspace=space, defaults={
            "state": SourceMigrationGate.State.DRAINING, "owner_id": SourceMigrationGate.new_owner_id(),
            "heartbeat_at": now, "lease_expires_at": now + timedelta(hours=1)})
    sent.clear()
    assert service.sweep_changed() == 1
    assert [serial for serial, _standing in sent] == ["waits-b"]
    Makerspace.objects.filter(pk=space.pk).update(lifecycle_state="active")
    SourceMigrationGate.objects.filter(makerspace=space).update(
        state=SourceMigrationGate.State.OPEN, owner_id=None)
    assert service.sweep_changed() == 1
    assert sent[-1][0] == "waits-a"
