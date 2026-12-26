"""persona-fx-borrowers F6 without a database: who counts as a payer without an account, and who may open a link."""

from types import SimpleNamespace

import pytest
from rest_framework.exceptions import NotFound

from apps.payments import pay_links
from apps.payments.pay_links import payer_has_no_account


def test_no_member_or_a_walk_in_member_pays_by_link_and_an_account_does_not():
    assert payer_has_no_account(None, set())
    assert payer_has_no_account(5, {5})
    assert not payer_has_no_account(6, {5})


class _Rows:
    """The link table with one live link; it honours the filters `resolve` sends."""

    def __init__(self, link):
        self.link = link

    def select_related(self, *_names):
        return self

    def filter(self, **wanted):
        hidden = wanted.get("payment__member_id__isnull") and self.link.payment.member_id is not None
        return _Rows(None) if hidden else self

    def first(self):
        return self.link


def _payment(member_id):
    return SimpleNamespace(pk=41, member_id=member_id, makerspace="owner", via_makerspace=None)


@pytest.fixture
def people(monkeypatch):
    walk_ins = {5}
    monkeypatch.setattr(pay_links, "walk_in_ids", lambda ids: walk_ins & set(ids))
    monkeypatch.setattr(pay_links, "feature_enabled", lambda _space, _key: True)
    return walk_ins


def _open(monkeypatch, member_id):
    link = SimpleNamespace(payment=_payment(member_id))
    monkeypatch.setattr(pay_links, "PaymentPayLink", SimpleNamespace(objects=_Rows(link)))
    return pay_links.require_live_link("tok") is link


def test_a_walk_ins_link_opens_and_ends_when_the_record_becomes_an_account(people, monkeypatch):
    assert _open(monkeypatch, None)
    assert _open(monkeypatch, 5)
    people.clear()
    with pytest.raises(NotFound):
        _open(monkeypatch, 5)


def test_a_link_never_opens_the_charge_of_an_account(people, monkeypatch):
    with pytest.raises(NotFound):
        _open(monkeypatch, 6)


def test_a_payer_without_an_account_returns_to_the_public_page(people):
    area = lambda space: f"area:{space}"  # noqa: E731
    for member_id in (None, 5):
        assert "/pay/complete?attempt=" in pay_links.payer_return_url(_payment(member_id), area)
    assert pay_links.payer_return_url(_payment(6), area) == "area:owner"
    routed = _payment(6)
    routed.via_makerspace = "routed"
    assert pay_links.payer_return_url(routed, area) == "area:routed"
