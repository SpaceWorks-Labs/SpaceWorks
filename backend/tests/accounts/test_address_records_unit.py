"""Decision 2287: which typed addresses count as the person's own (no database)."""
from types import SimpleNamespace as Row

from apps.accounts import address_records as records
from apps.accounts.address_ownership import confirmed_address
from apps.accounts.erasure_catalog import ELSEWHERE, SCRUBBED
from apps.accounts.serializers_account_deletion import AccountDeletionGuestRecordsSerializer


def _tables(monkeypatch, **tables):
    monkeypatch.setattr(records, "address_rows", lambda label, own, space=None, *, erasing=False: [
        row for row in tables.get(label.rpartition(".")[2], []) if own and row.address == getattr(own, "current", own)])


def test_only_a_confirmed_address_counts_and_in_sign_in_form():
    assert confirmed_address(Row(email=" Ada@Example.test ", email_verified_at=None)) == ""
    assert confirmed_address(Row(email=" Ada@Example.test ")) == ""
    assert confirmed_address(Row(email=" Ada@Example.test ", email_verified_at="2026-01-01")) == "ada@example.test"


def test_nothing_is_read_without_an_address():
    for label in records.ADDRESS_ONLY:
        assert records.address_rows(label, "") == []


def test_a_tax_detail_is_found_through_the_gift(monkeypatch):
    _tables(monkeypatch, Donation=[Row(address="a@x.test", pk=1, tax_detail_id=9), Row(address="b@x.test", pk=2, tax_detail_id=8)],
            DonationPledge=[Row(address="a@x.test", pk=1, tax_detail_id=None)])
    assert records.address_pks("payments.DonorTaxDetail", "a@x.test", 1) == {9}
    assert records.address_pks("payments.Donation", "a@x.test", 1) == {1}
    assert records.address_pks("makerspaces.GuestPass", "a@x.test", 1) == set()


def test_the_preview_counts_each_kind(monkeypatch):
    _tables(monkeypatch, Donation=[Row(address="a@x.test")] * 2, ShopOrder=[Row(address="a@x.test")])
    person = Row(email="A@x.test", email_verified_at="2026-01-01")
    counts = records.address_counts(person)
    assert {kind: count for kind, count in counts.items() if count} == {"donations": 2, "shop_orders": 1}
    assert set(counts) == set(AccountDeletionGuestRecordsSerializer().fields)


def test_the_purge_has_a_rule_for_every_kind():
    kinds = {label for label, kind in records.ADDRESS_ONLY.items() if kind.count}
    assert kinds <= {*SCRUBBED, *ELSEWHERE}
