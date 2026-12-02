"""Decision 977: the hand-written groupings/0002 migration matches the model state (`makemigrations --check`)."""
import pytest
from django.core.management import call_command

pytestmark = [pytest.mark.django_db]


def test_groupings_has_no_pending_model_changes():
    call_command("makemigrations", "groupings", "--check", "--dry-run", verbosity=0)
