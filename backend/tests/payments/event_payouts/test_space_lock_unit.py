"""Finance work holds its space before it writes; only due removals also run in an archived space. No database."""
from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest

from apps.payments.event_payouts import retention, worker_boundary as module


class Locked(Exception):
    pass


@pytest.fixture
def asked(monkeypatch):
    calls = []

    def lock(ids, **options):
        calls.append((ids, options))
        raise Locked  # nothing after the lock is of interest here

    seed = NS(pk=3, makerspace_id=7, owner_member_id=None, obligation_id=None)
    monkeypatch.setattr(module, "lock_makerspace_rows", lock)
    monkeypatch.setattr(module, "prepared_scope", lambda space_id: nullcontext())
    monkeypatch.setattr(module, "account_fences", lambda *args: nullcontext())
    monkeypatch.setattr(module, "transaction", NS(atomic=nullcontext))
    for name in ("FinanceAttachment", "EventPayoutObligation"):
        monkeypatch.setattr(module, name, NS(objects=NS(get=lambda pk: seed)))
    return calls


@pytest.mark.parametrize("run,archived", [
    (lambda: module.locked_asset(3).__enter__(), ()),
    (lambda: module.locked_obligation(3).__enter__(), ()),  # a reminder is no reason to write in a closed space
    (lambda: retention.expire_asset(3), (7,)),
    (lambda: retention.purge_payees(3), (7,)),
], ids=["file", "reminder", "due-file", "due-payee"])
def test_the_space_is_locked_for_writing(asked, run, archived):
    with pytest.raises(Locked):
        run()
    assert asked == [((7,), {"role": "write", "archived_cleanup": archived})]
