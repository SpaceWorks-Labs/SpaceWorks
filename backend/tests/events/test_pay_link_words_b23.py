"""The pay-link mail says how the person joined (backend-B23 r4 F2). No database."""

from types import SimpleNamespace

import pytest

from apps.events import orders_pay_link


@pytest.mark.parametrize("creator,words", [(2, "You signed up for Workshop"), (5, "You signed up for Workshop"), (9, "Space added you to Workshop"),
                                           (None, "Your place at Workshop (Space) is not paid yet")])
def test_the_first_sentence_is_true_for_how_they_joined(monkeypatch, creator, words):
    member = SimpleNamespace(pk=2, preferred_language="")
    event = SimpleNamespace(title="Workshop", makerspace=SimpleNamespace(name="Space", pk=4, default_language="en"))
    monkeypatch.setattr(orders_pay_link, "_added_by", lambda row: creator)
    monkeypatch.setattr(orders_pay_link, "actor_ids_for", lambda user: {user.pk, 5})  # 5 was linked into 2
    subject, text = orders_pay_link._words(SimpleNamespace(event=event, member=member),
                                           SimpleNamespace(currency="usd", amount=20), "/pay")
    assert subject == "Payment for Workshop" and text.startswith(words) and "/pay" in text
    assert ("added you" in text) is (creator == 9)
