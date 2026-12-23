"""B12 F3: a suspended owner's rows must not head the one-row worker batches for ever."""

import pytest

from apps.accounts.models import User
from apps.accounts.saved_details import tasks
from apps.accounts.saved_details.models import MemberSavedAsset

pytestmark = pytest.mark.django_db


def _asset(name, **user_fields):
    user = User.objects.create_user(username=name, **user_fields)
    return MemberSavedAsset.objects.create(user=user, state="validating", object_key=f"{name}-final",
                                           staging_key=f"{name}-stage", verification_key=f"{name}-verify",
                                           size_bytes=10)


def test_a_suspended_owner_does_not_block_others(monkeypatch):
    _asset("b12-suspended", access_status=User.AccessStatus.SUSPENDED)
    ready = _asset("b12-active")
    seen = []
    monkeypatch.setattr(tasks.bounded, "rows", lambda limit, heavy=False: 1)
    monkeypatch.setattr(tasks, "validate_resume", seen.append)
    tasks.process_saved_details()
    assert seen == [ready.pk]


def test_a_failing_row_moves_behind_the_others(monkeypatch):
    first, second = _asset("b12-first"), _asset("b12-second")
    seen = []

    def validate_resume(pk):
        seen.append(pk)
        raise RuntimeError("storage")

    monkeypatch.setattr(tasks.bounded, "rows", lambda limit, heavy=False: 1)
    monkeypatch.setattr(tasks, "validate_resume", validate_resume)
    tasks.process_saved_details()
    tasks.process_saved_details()
    assert seen == [first.pk, second.pk]
