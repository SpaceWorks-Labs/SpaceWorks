"""EVT-GAP-CD: Apple wallet web-service writes (`wallet-apple-registration`, `wallet-apple-log`).

These routes have no account, so the role family is the pass's own token, and the tenant boundary is that a token only
opens its own pass. Decision recorded: a REVOKED card's pass may still register or unregister a device (the card's
standing gates the pass CONTENT through `update_allowed`, not the device list)."""
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.card_designs.models import WalletDeviceRegistration, WalletPass
from apps.card_designs.wallet.credentials import auth_token, digest
from apps.makerspaces import member_card_services as cards
from tests.l3_local.helpers import card_space, manager, member

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def apple_credentials(monkeypatch):
    monkeypatch.setattr("apps.card_designs.wallet.views_apple.apple_for",
                        lambda space_id: SimpleNamespace(pass_type_id="pass.test"))


def _pass(slug, serial):
    space = card_space(slug, features=("membership.wallet_passes",))
    sm = manager(space)
    card = cards.issue_card(sm, member(space)[1])
    row = WalletPass.objects.create(makerspace=space, member_card=card, platform="apple", serial=serial,
                                    auth_token_digest=digest(auth_token(serial)), content_digest="x")
    return sm, card, row


def _call(serial, method, token_serial=None, header=None, **body):
    url = f"/api/v1/wallet/apple/v1/devices/dev-1/registrations/pass.test/{serial}"
    auth = header if header is not None else f"ApplePass {auth_token(token_serial or serial)}"
    return getattr(APIClient(), method)(url, body or None, format="json", HTTP_AUTHORIZATION=auth)


def test_a_token_opens_only_its_own_pass_and_a_missing_or_malformed_header_is_401():
    _sm, _card, mine = _pass("cdw-own", "cdw-serial-a")
    _sm2, _card2, other = _pass("cdw-other", "cdw-serial-b")
    for method in ("post", "delete"):
        assert _call(other.serial, method, token_serial=mine.serial).status_code == 401  # a foreign pass looks unknown
        assert _call(mine.serial, method, header="").status_code == 401
        assert _call(mine.serial, method, header="Bearer x").status_code == 401
        assert _call("cdw-no-such-serial", method).status_code == 401  # same answer as a wrong token: no oracle
    assert not WalletDeviceRegistration.objects.exists()
    assert not AuditLog.objects.filter(action__startswith="wallet_pass.device_").exists()


def test_register_and_unregister_still_work_for_a_pass_whose_card_was_revoked():
    sm, card, row = _pass("cdw-revoked", "cdw-serial-r")
    cards.revoke_card(sm, card)
    row.refresh_from_db()
    assert row.voided_at is not None  # revoking voids the pass; the device must still register to fetch the voided copy
    assert _call(row.serial, "post", pushToken="t1").status_code == 201
    assert WalletDeviceRegistration.objects.filter(wallet_pass=row).count() == 1
    assert _call(row.serial, "delete").status_code == 200
    assert not WalletDeviceRegistration.objects.filter(wallet_pass=row).exists()
    assert AuditLog.objects.filter(action="wallet_pass.device_registered", makerspace=row.makerspace).count() == 1


def test_the_apple_log_endpoint_accepts_and_drops_everything_without_a_token():
    before = (AuditLog.objects.count(), WalletDeviceRegistration.objects.count())
    answer = APIClient().post("/api/v1/wallet/apple/v1/log", {"logs": ["error with token abc"]}, format="json")
    assert answer.status_code == 200 and not answer.content
    assert (AuditLog.objects.count(), WalletDeviceRegistration.objects.count()) == before
