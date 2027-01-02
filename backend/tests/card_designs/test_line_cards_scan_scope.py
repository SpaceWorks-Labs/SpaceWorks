from types import SimpleNamespace
from unittest.mock import Mock

from apps.card_designs import scan


def test_live_holder_constrains_the_holder_lookup_to_the_token_space(monkeypatch):
    token = SimpleNamespace(holder_kind="member_card", holder_id=17)
    row = Mock()
    row.first.return_value = token
    monkeypatch.setattr(scan.CardVerifyToken.objects, "filter", Mock(return_value=row))
    holder = Mock()
    holder.filter.return_value.first.return_value = None
    monkeypatch.setattr(scan, "registered", lambda: {
        "member_card": SimpleNamespace(model=lambda: SimpleNamespace(objects=holder)),
    })
    assert scan.live_holder(42, "s" * 43) == (None, None)
    holder.filter.assert_called_once_with(pk=17, makerspace_id=42)
