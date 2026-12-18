"""FLOW-PLATFORM: `rls_sync` run twice (decision 1123). The second run finds every policy current and changes nothing."""
import io

import pytest
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def test_rls_sync_is_idempotent_and_reports_no_failure_or_unresolvable_table():
    first = io.StringIO()
    call_command("rls_sync", stdout=first)
    second = io.StringIO()
    call_command("rls_sync", stdout=second)
    report = second.getvalue()
    assert "applied=0" in report and "failed=0" in report and "unresolvable=0" in report
    assert "failed=0" in first.getvalue() and "unresolvable=0" in first.getvalue()
