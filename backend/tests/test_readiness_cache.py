"""Frequent readiness probes do not repeat the full encrypted-row scan (no database)."""
import pytest

from apps.encryption import readiness
from apps.encryption.crypto import PiiUnavailable
from apps.operations import views_health
from config import gunicorn_metrics


def test_a_passed_scan_is_reused_and_a_failed_one_is_not(monkeypatch):
    calls, fail = [], [True]

    def scan():
        calls.append(1)
        if fail[0]:
            raise PiiUnavailable()

    clock = [1000.0]
    monkeypatch.setattr(readiness, "assert_ready", scan)
    monkeypatch.setattr(views_health, "monotonic", lambda: clock[0])
    monkeypatch.setattr(views_health, "_encryption_ready_until", 0.0)
    for _ in range(2):
        with pytest.raises(PiiUnavailable):
            views_health._assert_encryption_ready()
    assert len(calls) == 2
    fail[0] = False
    views_health._assert_encryption_ready()
    views_health._assert_encryption_ready()
    assert len(calls) == 3
    clock[0] += views_health.ENCRYPTION_READY_SECONDS
    views_health._assert_encryption_ready()
    assert len(calls) == 4


def test_access_log_line_carries_the_request_id():
    assert "%({x-request-id}o)s" in gunicorn_metrics.access_log_format
