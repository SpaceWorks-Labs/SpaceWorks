"""aud-security-3-r5 F2: a loan that comes back after the erasure loses the contact too (no database)."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace as Row

import pytest

from apps.accounts import account_purge, late_returns as late
from apps.accounts.audit_events import fingerprint
from apps.accounts.models import User

LOAN = "hardware_requests.HardwareRequest"


class Rows(list):
    """A queryset that remembers the filters it was given."""

    def __init__(self, rows=(), asked=None):
        super().__init__(rows)
        self.asked = asked if asked is not None else []

    def filter(self, *args, **kwargs):
        self.asked.append(kwargs)
        return self

    def order_by(self, *args):
        return self

    only = distinct = order_by

    def iterator(self):
        return iter(self)

    def exists(self):
        return bool(self)

    def values_list(self, *args, **kwargs):
        return Rows(row.makerspace_id for row in self)


@pytest.fixture
def world(monkeypatch):
    loans = Rows([Row(makerspace_id=7, requester_contact_email=" Ada@x.test "), Row(makerspace_id=8, requester_contact_email="b@x.test")])
    state = Row(loans=loans, erased=Rows([Row(pk=1, username="deleted-1")]), scrubbed=[], audits=[], closed=set(), marks=[])

    @contextmanager
    def gate(tenant, operation, counts):
        counts["skipped"] += tenant in state.closed
        yield tenant not in state.closed
    monkeypatch.setattr(late, "_finished", lambda label: state.loans)
    monkeypatch.setattr(late, "accounts_that_left", lambda marks: state.marks.append(marks) or {"1"})
    monkeypatch.setattr(User, "objects", state.erased)
    monkeypatch.setattr(late, "fanout_tenant_write", gate)
    monkeypatch.setattr(late.transaction, "atomic", nullcontext)
    monkeypatch.setattr(late, "lock_shared_pii_fences", lambda ids: None)
    monkeypatch.setattr(late, "lock_makerspace_rows", lambda ids, **kwargs: Row(get=lambda: Row(pk=ids[0])))
    monkeypatch.setattr(late, "OwnAddresses", lambda user: "own")
    monkeypatch.setattr(late, "address_rows", lambda label, own, tenant, erasing: ["theirs"] if tenant == 7 and erasing else [])
    monkeypatch.setattr(late, "scrub_tenant", lambda user, tenant, **kwargs: state.scrubbed.append((user.pk, tenant, kwargs)))
    monkeypatch.setattr(late.audit, "record", lambda actor, action, **kwargs: state.audits.append((action, kwargs["makerspace"].pk)))
    return state


def run():
    counts = {"purged": 0, "skipped": 0, "failed": 0}
    late.clear_late_returns(counts)
    return counts


def test_a_finished_loan_of_an_erased_account_is_cleared_and_nobody_elses(world):
    assert run() == {"purged": 0, "skipped": 0, "failed": 0}
    # In space 8 the account was found by its address, but no loan there was made while it was theirs.
    assert world.scrubbed == [(1, 7, {"username": "deleted-1", "own": "own"})]
    assert world.audits == [("account.tenant_identity_scrubbed", 7)]
    assert world.marks[0] == {fingerprint("ada@x.test"), fingerprint("b@x.test")}


def test_only_erased_accounts_are_asked_for(world):
    run()
    asked = [found for found in world.erased.asked if "pk__in" in found]
    assert asked and all(found["account_purged_at__isnull"] is False for found in asked)


def test_a_paused_space_waits_and_a_failing_one_does_not_stop_the_next(world, monkeypatch):
    world.closed = {7}
    assert run()["skipped"] == 1 and world.scrubbed == []
    world.closed = set()

    def broken(user, tenant):
        if tenant == 7:
            raise RuntimeError("storage")
        world.scrubbed.append(tenant)
    monkeypatch.setattr(late, "_clear", broken)
    assert run()["failed"] == 1 and world.scrubbed == [8]


def test_an_account_that_fails_does_not_hold_up_the_others_of_its_space(world, monkeypatch):
    world.loans[:] = world.loans[:1]
    world.erased[:] = [Row(pk=number, username=f"deleted-{number}") for number in (1, 2, 3)]

    def broken(user, tenant):
        if user.pk == 2:
            raise RuntimeError("storage")
        world.scrubbed.append(user.pk)
    monkeypatch.setattr(late, "_clear", broken)
    assert run()["failed"] == 1 and world.scrubbed == [1, 3]


def test_a_second_run_finds_nothing(world):
    world.loans.clear()
    assert run()["failed"] == 0 and world.scrubbed == []


def test_a_loan_still_out_is_not_read():
    sql = str(late._finished(LOAN).query)
    assert "NOT" in sql and "issued" in sql and "anonymous_requester" in sql
    assert set(late.LENT) == {LOAN}


def test_the_daily_job_runs_it(monkeypatch):
    ran = []
    monkeypatch.setattr("apps.accounts.apple_revocation.sweep_revocations", lambda *_rest: None)
    monkeypatch.setattr(account_purge, "end_for_deleted_accounts", lambda counts, *, without=(): None)
    monkeypatch.setattr(User, "objects", Rows())
    monkeypatch.setattr(account_purge, "clear_late_returns", lambda counts: ran.append(counts))
    assert account_purge.purge_deleted_accounts() is ran[0]
