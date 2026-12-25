"""The wallet sweep across spaces: an archived, paused or frozen one never holds up another (servability-r2 F2)."""
from datetime import timedelta
from types import SimpleNamespace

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


def _move(space):
    """What the cutover leaves behind: `_archive_locked` and `mark_migrated_out`."""
    now = timezone.now()
    Makerspace.objects.filter(pk=space.pk).update(archived_at=now)
    SourceMigrationGate.objects.update_or_create(makerspace=space, defaults={
        "state": SourceMigrationGate.State.MIGRATED_OUT, "owner_id": SourceMigrationGate.new_owner_id(),
        "heartbeat_at": now, "lease_expires_at": now + timedelta(hours=1)})


def test_the_passes_of_a_space_that_moved_stay_as_they_are(monkeypatch):
    """servability-r3 F2: it is archived here and still open on its new server."""
    from django.urls import reverse
    from rest_framework.test import APIClient

    from apps.card_designs.models import WalletDeviceRegistration
    from apps.card_designs.wallet.credentials import digest
    monkeypatch.setattr("apps.card_designs.wallet.views_apple.apple_for",
                        lambda *_: SimpleNamespace(pass_type_id="pass.test"))
    monkeypatch.setattr("apps.card_designs.wallet.apple.build_pkpass",
                        lambda _row, content: content["standing"].encode())
    rows = {}
    for slug in ("moved", "archived"):
        space, row = _pass(slug, age=5)
        WalletPass.objects.filter(pk=row.pk).update(platform="apple", pass_type_id="pass.test",
                                                    auth_token_digest=digest(slug))
        WalletDeviceRegistration.objects.create(
            wallet_pass=row, device_digest=digest(slug), push_token=f"token-{slug}")
        rows[slug] = (space, row)
    _move(rows["moved"][0])
    Makerspace.objects.filter(pk=rows["archived"][0].pk).update(archived_at=timezone.now())
    api = APIClient()

    def ask(slug):
        listed = api.get(reverse("wallet-apple-serials", kwargs={"device": slug, "pass_type": "pass.test"}))
        latest = api.get(reverse("wallet-apple-pass", kwargs={"pass_type": "pass.test", "serial": slug}),
                         HTTP_AUTHORIZATION=f"ApplePass {slug}")
        return listed.status_code, latest.status_code, latest.content

    assert ask("moved") == (204, 304, b"")
    assert ask("archived") == (200, 200, b"revoked")
    due = service._due_passes(timezone.now()).values_list("pk", flat=True)
    assert set(due) == {rows["archived"][1].pk}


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
