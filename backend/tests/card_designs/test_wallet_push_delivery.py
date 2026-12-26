"""backend-B17 F1/F2: a wallet pass records its new content first, pushes after, and retries a bounded number
of times; a device Apple reports as gone is removed."""
import time

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.card_designs.models import WalletDeviceRegistration, WalletPass
from apps.card_designs.wallet import push, service
from apps.card_designs.wallet.apple_push import PushResult
from apps.card_designs.wallet.credentials import auth_token, digest
from apps.makerspaces import member_card_services as cards
from tests.l3_local.helpers import card_space, manager, member

pytestmark = pytest.mark.django_db


def _revoked_pass(slug, *devices):
    space = card_space(slug, features=("membership.wallet_passes",))
    sm = manager(space)
    card = cards.issue_card(sm, member(space)[1])
    row = WalletPass.objects.create(makerspace=space, member_card=card, platform="apple", serial=slug,
                                    pass_type_id="pass.test", auth_token_digest=digest(auth_token(slug)),
                                    content_digest="x")
    for device in devices:
        WalletDeviceRegistration.objects.create(wallet_pass=row, device_digest=digest(device), push_token=device)
    cards.revoke_card(sm, card)
    card.refresh_from_db()  # revoking works on its own locked row; the wallet update job loads the card fresh
    return card, row


def _serials(device, since):
    url = f"/api/v1/wallet/apple/v1/devices/{device}/registrations/pass.test"
    return APIClient().get(url, {"passesUpdatedSince": str(since)})


def test_a_device_that_asks_during_the_push_already_sees_the_new_pass(monkeypatch):
    since = int(time.time()) - 1
    card, row = _revoked_pass("b17-during-push", "phone")
    WalletPass.objects.filter(pk=row.pk).update(last_updated_at=row.created_at.replace(year=2000))
    seen = []

    def notify(wallet_pass):
        seen.append(_serials("phone", since))
        return PushResult(delivered=list(wallet_pass.devices.values_list("pk", flat=True)))

    monkeypatch.setattr("apps.card_designs.wallet.apple_push.notify", notify)
    assert service.refresh("member_card", card) == 1
    assert seen[0].status_code == 200 and seen[0].data["serialNumbers"] == [row.serial]


def test_one_dead_token_never_blocks_the_void_and_the_rest_are_retried_a_bounded_number_of_times(monkeypatch):
    since = int(time.time()) - 1
    card, row = _revoked_pass("b17-dead-token", "good", "dead", "busy")
    pushed = []

    def notify(wallet_pass):
        result = PushResult()
        for device in wallet_pass.devices.filter(push_pending=True).order_by("pk"):
            pushed.append(device.push_token)
            {"good": result.delivered, "dead": result.gone, "busy": result.failed}[device.push_token].append(device.pk)
        return result

    monkeypatch.setattr("apps.card_designs.wallet.apple_push.notify", notify)
    assert service.refresh("member_card", card) == 0
    assert _serials("good", since).data["serialNumbers"] == [row.serial]
    assert not WalletDeviceRegistration.objects.filter(wallet_pass=row, device_digest=digest("dead")).exists()
    removed = AuditLog.objects.get(action="wallet_pass.device_unregistered")
    assert removed.meta["reason"] == "push_gone"

    for _ in range(push.MAX_PUSH_ATTEMPTS + 2):
        service.sweep_changed()
    assert pushed.count("good") == 1 and pushed.count("busy") == push.MAX_PUSH_ATTEMPTS
    row.refresh_from_db()
    assert row.last_push_failed_at is None and not row.devices.filter(push_pending=True).exists()
    assert AuditLog.objects.filter(action="wallet_pass.push_failed", meta__gave_up=True).count() == 1


def test_one_pass_cannot_collect_unbounded_devices():
    from rest_framework.exceptions import ValidationError

    from apps.card_designs.wallet import devices

    _card, row = _revoked_pass("b17-device-cap")
    for number in range(devices.MAX_DEVICES_PER_PASS):
        devices.register_device(row, f"d{number}", "aa")
    assert devices.register_device(row, "d0", "bb") is False  # a known device may still refresh its token
    with pytest.raises(ValidationError):
        devices.register_device(row, "one-more", "aa")


def test_a_revoked_google_pass_is_retried_daily_until_google_confirms_it(monkeypatch, settings):
    _card, row = _revoked_pass("b17-void-outage")
    WalletPass.objects.filter(pk=row.pk).update(platform="google")
    answers = [False] * push.MAX_PUSH_ATTEMPTS + [True]
    sent = []
    monkeypatch.setattr("apps.card_designs.wallet.google.push_update",
                        lambda wallet_pass, content: sent.append(bool(wallet_pass.voided_at)) or answers.pop(0))
    for _ in range(push.MAX_PUSH_ATTEMPTS + 3):
        service.sweep_changed()
    assert len(sent) == push.MAX_PUSH_ATTEMPTS and all(sent)  # then it waits a day
    assert push.open_revocations(row.makerspace) == 1
    WalletPass.objects.filter(pk=row.pk).update(last_push_failed_at=timezone.now() - push.RETRY_VOID_EVERY)
    assert service.sweep_changed() == 1
    row.refresh_from_db()
    assert row.last_push_failed_at is None and push.open_revocations(row.makerspace) == 0
