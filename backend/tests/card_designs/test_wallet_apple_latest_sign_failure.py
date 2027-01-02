from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.card_designs.models import WalletPass
from apps.card_designs.wallet.credentials import auth_token, digest
from tests.card_designs.flow_cd_world import pair, rich_world

pytestmark = pytest.mark.django_db


def test_apple_latest_signing_failure_is_a_logged_503(monkeypatch, caplog):
    w = rich_world("wallet-apple-fail")
    token = auth_token("apple-fail")
    row = WalletPass.objects.create(makerspace=w.space, member_card=w.mc, platform="apple", serial="apple-fail",
                                    auth_token_digest=digest(token), pass_type_id="pass.test")
    monkeypatch.setattr("apps.card_designs.wallet.views_apple.apple_for",
                        lambda *_: SimpleNamespace(pass_type_id="pass.test"))
    monkeypatch.setattr("apps.card_designs.wallet.content.pass_content", lambda *_: {"standing": "valid"})
    monkeypatch.setattr("apps.card_designs.wallet.service.update_allowed", lambda *_: True)
    sign = Mock(side_effect=ValueError("mock signing failure"))
    monkeypatch.setattr("apps.card_designs.wallet.apple.build_pkpass", sign)
    response = APIClient().get(reverse("wallet-apple-pass", kwargs={"pass_type": "pass.test", "serial": row.serial}),
                               HTTP_AUTHORIZATION=f"ApplePass {token}")
    assert pair(response) == (503, "wallet_pass_build_failed")
    sign.assert_called_once()
    assert any(record.message == "wallet_pass_build_failed" and record.pass_id == row.pk
               for record in caplog.records)


def test_apple_device_routes_reject_malformed_request_bodies_and_tags(monkeypatch):
    w = rich_world("wallet-apple-bad-input")
    token = auth_token("bad-input")
    row = WalletPass.objects.create(makerspace=w.space, member_card=w.mc, platform="apple", serial="bad-input",
                                    auth_token_digest=digest(token), pass_type_id="pass.test")
    monkeypatch.setattr("apps.card_designs.wallet.views_apple.apple_for",
                        lambda *_: SimpleNamespace(pass_type_id="pass.test"))
    args = {"device": "test-device", "pass_type": "pass.test"}
    url = reverse("wallet-apple-registration", kwargs={**args, "serial": row.serial})
    api = APIClient()
    malformed = api.post(url, ["unexpected"], format="json", HTTP_AUTHORIZATION=f"ApplePass {token}")
    assert pair(malformed) == (400, "invalid")
    invalid_tag = api.get(reverse("wallet-apple-serials", kwargs=args), {"passesUpdatedSince": "9" * 40})
    assert pair(invalid_tag) == (400, "invalid")
