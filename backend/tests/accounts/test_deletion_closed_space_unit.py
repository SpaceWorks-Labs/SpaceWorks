"""Decision 2350: a deletion blocker says what really ends it, also in a closed space (no database)."""
from collections import Counter
from contextlib import nullcontext
from types import SimpleNamespace as Row

import pytest

from apps.accounts import account_deletion_blockers as rules, account_deletion_closed as closed, address_records as records
from apps.accounts.serializers_account_deletion import AccountDeletionBlockerSerializer
from apps.events.profile_photos import purge_scope
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.models_source_gate import SourceMigrationGate

MEMBER = Row(pk=1, access_status="active", is_superuser=False, role="requester")


class Values(list):
    def filter(self, *args, **kwargs):
        return self

    def values_list(self, *args, **kwargs):
        return self

    def first(self):
        return None

    def exists(self):
        return bool(self)


@pytest.fixture
def collect(monkeypatch):
    monkeypatch.setattr("apps.accounts.staff_identity.actor_ids_for", lambda user: {user.pk})
    monkeypatch.setattr(rules, "_manager_blockers", lambda user: [])
    monkeypatch.setattr(rules, "_governor_blockers", lambda user, organizations: [])
    monkeypatch.setattr(Makerspace, "objects", Values())

    def run(*, account=(), guest=(), state=None, gated=()):
        monkeypatch.setattr(rules, "open_obligations", lambda ids, now: Counter({(*key, 1): 1 for key in account}))
        monkeypatch.setattr(records, "unfinished_loans", lambda user: Counter(guest))
        monkeypatch.setattr(closed, "closed_spaces", lambda ids: state or {})
        return {(row["code"], row["makerspace_id"]): row for row in rules.collect(MEMBER, gated=gated, organizations=())}
    return run


def test_a_loan_without_an_account_has_its_own_code_and_says_what_to_do(collect):
    rows = collect(account=[("active_loans", 7)], guest=[7])
    assert set(rows) == {("active_loans", 7), ("active_loans_without_account", 7)}
    assert "without signing in" in rows["active_loans_without_account", 7]["detail"]
    assert "ask the staff" in rows["active_loans_without_account", 7]["detail"]
    assert "without signing in" not in rows["active_loans", 7]["detail"]
    assert not any(row["makerspace_closed"] for row in rows.values())
    assert set(rows["active_loans", 7]) == set(AccountDeletionBlockerSerializer().fields)


def test_only_a_loan_with_a_proven_address_blocks(monkeypatch):
    loans = [Row(pk=1, makerspace_id=7, requester_contact_verified=True),
             Row(pk=2, makerspace_id=7, requester_contact_verified=False),
             Row(pk=3, makerspace_id=8, requester_contact_verified=True)]
    monkeypatch.setattr(records, "OwnAddresses", lambda user: "own")
    # Loan 3 is back, so the purge may clear it.
    monkeypatch.setattr(records, "address_rows", lambda label, own, erasing=False: loans[2:] if erasing else loans)
    assert records.unfinished_loans(MEMBER) == {7: 1}


def test_an_archived_space_names_the_operator_for_every_loan(collect):
    rows = collect(account=[("active_loans", 7), ("unpaid_charges", 7), ("active_loans", 8)], guest=[7], state={7: "archived"})
    for code in ("active_loans", "active_loans_without_account"):
        assert "open it again" in rows[code, 7]["detail"] and rows[code, 7]["makerspace_closed"]
    assert "operator" not in rows["active_loans", 8]["detail"]
    # Charges of an archived space can still be paid.
    assert "still see and pay" in rows["unpaid_charges", 7]["detail"]


@pytest.mark.parametrize("why,words", [("moved", "moved to another server"), ("cancelled", "was cancelled"),
                                       ("archived", "open it again or to delete it")])
def test_a_closed_space_is_not_called_temporary_and_still_blocks(collect, why, words):
    rows = collect(account=[("active_loans", 7)], gated=[7], state={7: why})
    gate = rows["makerspace_gated", 7]
    assert words in gate["detail"] and "operator" in gate["detail"] and "temporarily" not in gate["detail"]
    # What is open in the copy is settled on the other server.
    assert (("active_loans", 7) in rows) == (why == "archived")


def test_a_frozen_space_is_temporary_and_says_when_to_ask(collect):
    for state in (None, {7: "paused"}, {7: "read_only"}):
        detail = collect(gated=[7], state=state)["makerspace_gated", 7]["detail"]
        assert "temporarily" in detail and "longer than a day" in detail


@pytest.mark.parametrize("why", ["paused", "read_only"])
def test_a_paused_or_read_only_space_blocks_only_with_something_open_and_names_the_operator(collect, why):
    assert collect(state={7: why}) == {}
    rows = collect(account=[("active_loans", 7), ("refund_in_progress", 7)], state={7: why})
    assert "staff cannot do this now. Ask the operator" in rows["active_loans", 7]["detail"]
    assert rows["active_loans", 7]["makerspace_closed"] == (why == "paused")
    assert "operator" not in rows["refund_in_progress", 7]["detail"]  # it settles by itself


@pytest.mark.parametrize("why", ["paused", "read_only", "archived", "moved"])
def test_every_row_of_a_paused_space_says_so_and_no_other_does(collect, why):
    """A paused space shows its members nothing, so no screen links there, not even for charges (r7 F1)."""
    rows = collect(account=[("active_loans", 7), ("unpaid_charges", 7), ("refund_in_progress", 7), ("active_loans", 8)],
                   gated=[7], state={7: why})
    assert {row["makerspace_paused"] for (_code, space), row in rows.items() if space == 7} == {why == "paused"}
    assert rows["active_loans", 8]["makerspace_paused"] is False


def test_no_space_loses_its_last_blocker(collect):
    assert set(collect(account=[("active_loans", 7)], state={7: "moved"})) == {("active_loans", 7)}


def test_why_a_space_is_closed(monkeypatch):
    monkeypatch.setattr(SourceMigrationGate, "objects", Values([1]))
    monkeypatch.setattr(Makerspace, "objects", Values([
        (1, "active", "2026-01-01", None), (2, "aborted", None, None), (3, "active", "2026-01-01", None),
        (4, "suspended", None, None), (5, "importing", None, None), (6, "active", None, "2026-01-01"),
        (7, "active", None, None)]))
    assert closed.closed_spaces({1, 2, 3, 4, 5, 6, 7}) == {
        1: "moved", 2: "cancelled", 3: "archived", 4: "paused", 6: "read_only"}


@pytest.mark.parametrize("purge", [True, False])
@pytest.mark.parametrize("moved", [True, False])
def test_the_copy_a_move_left_can_be_purged_also_with_profile_photos(monkeypatch, purge, moved):
    """Otherwise the operator's way out would end in 423: the gate of such a copy never opens again."""
    asked = []
    monkeypatch.setattr(purge_scope, "_snapshot", lambda *args: ((1, 2, 3, 7, None),))
    monkeypatch.setattr(purge_scope, "in_domain_transaction", lambda: False)
    monkeypatch.setattr(SourceMigrationGate, "objects", Values([7] if moved else []))
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.boundary_tenant_write", lambda pk: asked.append(pk) or nullcontext())
    monkeypatch.setattr(purge_scope, "current", lambda: None)

    def stop():
        raise LookupError("far enough")
    monkeypatch.setattr(purge_scope.transaction, "atomic", stop)
    with pytest.raises(LookupError), purge_scope.presentation_purge_scope(7, purge_writers=set() if purge else None):
        pass
    assert asked == ([] if purge and moved else [7])
