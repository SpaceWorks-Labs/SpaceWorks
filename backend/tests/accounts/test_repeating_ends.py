"""Decision 2264: every model with a repeating column says whether account deletion ends it (no database)."""

from unittest.mock import create_autospec
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from django.apps import apps

from apps.accounts.repeating_ends import ENDED, NOT_THEIRS
from apps.payments.donations import identity, pledges, services  # noqa: F401 - raise_period imports them under the patch

APPS = Path(__file__).resolve().parents[2] / "apps"
REPEATS = re.compile(
    r"interval|cadence|frequency|recurr|rrule|renew|repeat|period_(start|key)|remind_at|last_reminded"
    r"|^next_(due|run|charge|bill|renewal|occurrence|send|raise)")
PROVIDER_SUBSCRIPTION = re.compile(
    r"stripe\.Subscription|\.subscription\.create|/v1/subscriptions|mode[\"']?\s*[:=]\s*[\"']subscription"
    r"|setup_future_usage|off_session")


def _repeating():
    return {model._meta.label for model in apps.get_models()
            if any(REPEATS.search(field.name) for field in model._meta.concrete_fields)
            and model._meta.label != "operations.CloudTaskState"}  # the platform's own job clock


def test_every_repeating_model_is_ended_with_the_account_or_says_why_not():
    assert not set(ENDED) & set(NOT_THEIRS)
    listed = set(ENDED) | set(NOT_THEIRS)
    assert _repeating() - listed == set(), "say in accounts/repeating_ends.py what ends it when its person leaves"
    assert listed - _repeating() == set(), "a listed model no longer repeats"
    assert all(reason.strip() for reason in [*ENDED.values(), *NOT_THEIRS.values()])


def test_no_payment_provider_holds_a_subscription_that_deletion_would_leave_running():
    found = [path.relative_to(APPS).as_posix() for path in APPS.rglob("*.py")
             if "migrations" not in path.parts and PROVIDER_SUBSCRIPTION.search(path.read_text(encoding="utf-8"))]
    assert found == [], "cancel it at the provider after the deletion commits, with a retry (decision 2264)"


def test_a_pledge_of_a_deleted_account_raises_nothing(monkeypatch):
    """Holds before the daily job has ended pledges of accounts that were deleted earlier."""
    row = SimpleNamespace(status="active", next_due_on=date(2026, 1, 1), ends_on=None,
                          donor=SimpleNamespace(deletion_requested_at="2026-01-01"))
    rows = SimpleNamespace(select_for_update=lambda **_: SimpleNamespace(get=lambda: row))

    class Atomic:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(pledges.transaction, "atomic", Atomic)
    monkeypatch.setattr(pledges, "require_fundraising_locked", lambda *a, **k: None)
    monkeypatch.setattr(pledges, "lock_related_makerspaces", create_autospec(pledges.lock_related_makerspaces, side_effect=lambda *a, **k: rows))
    assert pledges.raise_period(SimpleNamespace(pk=1, makerspace_id=1), date(2026, 1, 2)) is None
    assert row.next_due_on == date(2026, 1, 1)
