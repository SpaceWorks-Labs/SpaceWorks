"""Decision 2233: the card check page confirms the card but not the child (no database)."""
from types import SimpleNamespace

import pytest

from apps.card_designs import verification as cards


def fake(**methods):
    return SimpleNamespace(**methods)


@pytest.mark.parametrize(("withheld", "holder"), [
    (False, {"name": "Asha", "photo_url": "signed"}), (True, {"name": "Name withheld", "photo_url": None})])
def test_card_check(monkeypatch, withheld, holder):
    card = fake(pk=3, makerspace_id=1, verify_show_name=True, verify_show_photo=True, photo_object_key="k")
    spec = fake(model=lambda: fake(objects=fake(filter=lambda **kw: fake(first=lambda: card))),
                switched_on=lambda c: True, public_verify=lambda c: True, standing=lambda c: "valid",
                issuer=lambda c: "Lab", snapshot=lambda c: {"name": "Asha"}, account_id=lambda c: 9)
    token = fake(holder_kind="event_card", holder_id=3, makerspace_id=1, retired_at=None,
                 makerspace=fake(timezone="UTC"))
    monkeypatch.setattr(cards, "SHAPE", fake(fullmatch=lambda t: True))
    monkeypatch.setattr(cards, "CardVerifyToken", fake(
        objects=fake(select_related=lambda *a: fake(filter=lambda **kw: fake(first=lambda: token)))))
    monkeypatch.setattr(cards, "registered", lambda: {"event_card": spec})
    monkeypatch.setattr(cards, "_count", lambda *a: None)
    monkeypatch.setattr(cards, "_photo_url", lambda c: "signed")
    monkeypatch.setattr(cards, "public_display_name_for_snapshot", lambda name, user: name)
    user = fake(deletion_requested_at=None)
    monkeypatch.setattr(cards, "get_user_model", lambda: fake(
        objects=fake(filter=lambda **kw: fake(first=lambda: user))))
    monkeypatch.setattr(cards, "minor_without_consent", lambda u: withheld)
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda space, **_more: True)
    assert cards.check("token")["holder"] == holder
