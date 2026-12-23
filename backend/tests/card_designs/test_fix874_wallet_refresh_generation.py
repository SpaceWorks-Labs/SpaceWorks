"""FIX-874: wallet refresh bumps generation in SQL, so a concurrent refresh's increment is never lost."""
import pytest
from django.db.models import F

from apps.card_designs.models import WalletPass
from apps.card_designs.wallet import service
from apps.card_designs.wallet.credentials import auth_token, digest
from apps.makerspaces import member_card_services as cards
from tests.l3_local.helpers import card_space, manager, member

pytestmark = pytest.mark.django_db


def test_a_concurrent_generation_bump_is_not_overwritten(monkeypatch):
    space = card_space("fix874-wallet-gen", features=("membership.wallet_passes",))
    card = cards.issue_card(manager(space), member(space)[1])
    row = WalletPass.objects.create(makerspace=space, member_card=card, platform="apple", serial="fix874-serial",
                                    auth_token_digest=digest(auth_token("fix874-serial")), content_digest="x",
                                    generation=5)
    monkeypatch.setattr(service, "update_allowed", lambda *a, **k: True)
    monkeypatch.setattr(service, "pass_content", lambda *a, **k: {"k": "v"})

    def push_while_another_refresh_commits(_row):
        WalletPass.objects.filter(pk=row.pk).update(generation=F("generation") + 1)  # the other worker's increment

    monkeypatch.setattr("apps.card_designs.wallet.apple_push.notify", push_while_another_refresh_commits)

    assert service.refresh("member_card", card) == 1
    assert WalletPass.objects.get(pk=row.pk).generation == 7
