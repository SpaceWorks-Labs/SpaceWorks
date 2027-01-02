"""The integrity job queued checks into a space without admitting the write (CI part 5)."""
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.core import lock_order
from apps.events.models_r2_l2 import SubmissionIntegrityCheck
from apps.events.submissions import integrity_jobs
from apps.events.submissions.models_projects import SubmissionSnapshot
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def locked(monkeypatch):
    """The spaces whose row was taken for a write."""
    seen, acquire = set(), lock_order._acquire_rows

    def spy(rows, *, writes, **kwargs):
        seen.update(writes)
        return acquire(rows, writes=writes, **kwargs)

    monkeypatch.setattr(lock_order, "_acquire_rows", spy)
    return seen


def test_queueing_integrity_checks_admits_the_write(locked, monkeypatch):
    space = make_space("integrity-admitted")
    rows = SimpleNamespace(alias=lambda **_kw: rows, filter=lambda **_kw: rows, order_by=lambda *_a: rows,
                           values_list=lambda *_a: [(1, 2)])
    monkeypatch.setattr(SubmissionSnapshot.objects, "filter", lambda **_kw: rows)
    written = []
    monkeypatch.setattr(SubmissionIntegrityCheck.objects, "get_or_create",
                        lambda **_kw: written.append(space.pk in locked) or (None, True))
    assert integrity_jobs.enqueue_checks(space, timezone.now()) == 1
    assert written == [True]
