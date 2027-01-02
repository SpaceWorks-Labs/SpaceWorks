"""Decisions 2287 and 2307: whose a record with only an address is, by proof and by time (no database)."""
from datetime import UTC, datetime
from types import SimpleNamespace as Row

import pytest

from apps.accounts import address_ownership as ownership
from apps.accounts.audit_events import fingerprint

OLD, NEW, THIRD = "old@x.test", "new@x.test", "third@x.test"


def day(number):
    return datetime(2026, 1, number, tzinfo=UTC)


class Events:
    """The audit rows the module reads: ``(holder, when, action, meta)``."""

    def __init__(self, rows):
        self.rows = sorted(rows, key=lambda row: row[1])

    def __call__(self, **filters):
        marks = filters.get("meta__previous_email_hash__in")
        holders = filters.get("target_id__in")
        return Events([row for row in self.rows if (holders is None or row[0] in holders)
                       and (marks is None or row[3].get("previous_email_hash") in marks)])

    def order_by(self, *_columns):
        return self

    def values_list(self, *columns, flat=False):
        if flat:
            return [row[0] for row in self.rows]
        return [(when, action, holder, meta) for holder, when, action, meta in self.rows]


def moved(holder, when, old, **meta):
    return (holder, day(when), ownership.CHANGED, {"previous_email_hash": fingerprint(old), **meta})


@pytest.fixture
def owned(monkeypatch):
    def build(*events, pk=1, email=NEW, confirmed=True):
        monkeypatch.setattr(ownership, "_events", Events(events))
        monkeypatch.setattr("apps.accounts.staff_identity.actor_ids_for", lambda user: {user.pk})
        return ownership.OwnAddresses(Row(pk=pk, email=email, email_verified_at=day(1) if confirmed else None))
    return build


def test_an_earlier_confirmed_address_counts_until_it_was_given_up(owned):
    own = owned(moved("1", 10, OLD))
    assert own.owns(" Old@X.test ", day(5)) and own.owns(NEW, day(20))
    assert not own.owns(OLD, day(11))


def test_a_later_holder_and_the_earlier_one_each_keep_their_own_records(owned):
    history = moved("1", 10, OLD), moved("2", 20, OLD)
    first = owned(*history)
    assert (first.owns(OLD, day(5)), first.owns(OLD, day(15))) == (True, False)
    second = owned(*history, pk=2, email=THIRD)
    assert (second.owns(OLD, day(5)), second.owns(OLD, day(15))) == (False, True)
    present = owned(*history, pk=3, email=OLD)
    assert [present.owns(OLD, day(when)) for when in (5, 15, 25)] == [False, False, True]


def test_what_an_erased_person_left_behind_is_never_the_next_holders(owned):
    """aud-security-3-r4 F1."""
    erased = ("1", day(10), ownership.PURGED, {"aliases": 0, "previous_email_hash": fingerprint(OLD)})
    gone, later = owned(erased, email="", confirmed=False), None
    assert (gone.owns(OLD, day(5)), gone.owns(OLD, day(15))) == (True, False)
    later = owned(erased, pk=2, email=OLD)
    assert (later.owns(OLD, day(5)), later.owns(OLD, day(15))) == (False, True)


def test_an_account_erased_without_a_confirmed_address_claims_nothing(owned):
    erased = ("1", day(10), ownership.PURGED, {"aliases": 0, "previous_email_hash": ""})
    assert not owned(erased, email="", confirmed=False)
    assert owned(erased, pk=2, email=OLD).owns(OLD, day(5))


def test_an_unconfirmed_address_claims_nothing_and_blocks_nothing(owned):
    # Staff typed OLD on account 2 and changed it in /control/ later: no proof, so account 1 keeps its records.
    typed = moved("2", 20, OLD, via="control", previous_confirmed=False)
    assert owned(typed, email=OLD).owns(OLD, day(5))
    nobody = owned(typed, pk=2, email=THIRD, confirmed=False)
    assert not nobody and not nobody.owns(OLD, day(5)) and not nobody.owns(THIRD, day(5))


def test_a_confirmed_address_changed_in_control_still_counts(owned):
    own = owned(moved("1", 10, OLD, via="control", previous_confirmed=True), confirmed=False)
    assert own.owns(OLD, day(5)) and not own.owns(NEW, day(5))


def test_addresses_an_intruder_went_through_are_not_the_owners(owned):
    undone = ("1", day(13), ownership.UNDONE, {"restored": True, "email_hash": fingerprint(OLD)})
    own = owned(moved("1", 10, OLD), moved("1", 12, THIRD), undone, email=OLD)
    assert own.owns(OLD, day(5)) and own.owns(OLD, day(20))
    assert not own.owns(THIRD, day(11))


def test_nobody_asks_the_history_for_an_empty_address(owned):
    assert not owned(moved("1", 10, OLD)).owns("", day(5))
