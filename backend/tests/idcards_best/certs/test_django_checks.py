"""Local: system checks pass and the events models match the migrations."""
from io import StringIO

import pytest
from cryptography.fernet import Fernet
from django.core.checks import run_checks
from django.core.management import call_command
from django.core.management.utils import get_random_secret_key


@pytest.mark.django_db
def test_system_checks_pass(settings):
    settings.SECRET_KEY = get_random_secret_key()
    settings.PII_MASTER_KEY = settings.PII_MASTER_KEY or Fernet.generate_key().decode()
    errors = [item for item in run_checks() if item.is_serious()]
    assert errors == []


@pytest.mark.django_db
def test_no_missing_events_migrations():
    out = StringIO()
    try:
        call_command("makemigrations", "events", "--check", "--dry-run", stdout=out)
    except SystemExit as exc:  # pragma: no cover - the failure message is the point
        raise AssertionError(out.getvalue()) from exc
