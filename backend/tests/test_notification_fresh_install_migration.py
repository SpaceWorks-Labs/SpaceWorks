"""integrations 0046: a fresh database starts sending; an upgraded one stays held."""

import importlib
from types import SimpleNamespace

import pytest
from django.db import connection
from django.db.migrations.loader import MigrationLoader
from django.utils import timezone

pytestmark = pytest.mark.django_db(transaction=True)

MIGRATION = ("integrations", "0046_fresh_install_sending")
decision = importlib.import_module("apps.integrations.migrations.0046_fresh_install_sending")


def _decide():
    # Run 0046's own RunPython against the exact historical state Django hands it (every dependency applied, 0046
    # not yet). Rewinding to 0045 is impossible on today's graph: integrations 0046 -> 0047 -> 0048 -> 0049 ->
    # accounts 0050_unified_accounts_convert, whose reverse refuses ("Account unification is irreversible").
    registry = MigrationLoader(connection).project_state(MIGRATION, at_end=False).apps
    decision.decide(registry, SimpleNamespace(connection=connection))


def _rerun_0046(prepare=None):
    from apps.integrations.models_cutover import NotificationCutover
    now = timezone.now()
    # The state 0041-0042 leave on any database before 0046 decides.
    NotificationCutover.objects.update_or_create(pk=1, defaults={
        "route": "receipt_only", "sending_enabled": False, "barrier_at": now, "copied_at": now,
        "reconciled_at": None, "activated_at": None, "snapshot": {}})
    if prepare:
        prepare()
    _decide()
    return NotificationCutover.objects.get(pk=1)


def test_empty_database_migrates_to_sending_allowed():
    from apps.integrations.notification_cutover import sending_allowed
    gate = _rerun_0046()
    assert gate.route == "canonical" and gate.sending_enabled
    assert gate.activated_at and gate.reconciled_at
    assert gate.snapshot["_install_branch"] == "fresh_install_active"
    assert sending_allowed() is True


def test_bootstrap_superuser_alone_still_counts_as_fresh():
    from apps.integrations.notification_cutover import sending_allowed

    # The migration-state model skips today's platform-authority notice signal.
    # Use the current migration schema because 0046's User lacks columns the table now requires.
    HistoricalUser = MigrationLoader(connection).project_state().apps.get_model("accounts", "User")
    gate = _rerun_0046(lambda: HistoricalUser.objects.using(connection.alias).create(
        username="bootstrap", email="bootstrap@example.test", password="!",
        is_staff=True, is_superuser=True, role="superadmin", account_kind="platform"))
    assert gate.snapshot["_install_branch"] == "fresh_install_active"
    assert sending_allowed() is True


def test_database_with_a_makerspace_stays_held():
    from apps.integrations.notification_cutover import sending_allowed
    from apps.makerspaces.models import Makerspace
    gate = _rerun_0046(lambda: Makerspace.objects.create(name="Existing", slug="existing-space"))
    assert gate.route == "receipt_only" and not gate.sending_enabled
    assert gate.activated_at is None and gate.reconciled_at is None
    assert gate.snapshot["_install_branch"] == "upgrade_held"
    assert sending_allowed() is False


def test_database_with_an_ordinary_account_stays_held():
    from apps.accounts.models import User
    from apps.integrations.notification_cutover import sending_allowed
    gate = _rerun_0046(lambda: User.objects.create_user(username="member", password="Member-pass-1!"))
    assert gate.snapshot["_install_branch"] == "upgrade_held"
    assert sending_allowed() is False


def test_an_already_activated_gate_is_left_alone():
    from apps.integrations.models_cutover import NotificationCutover
    activated = timezone.now()
    NotificationCutover.objects.update_or_create(pk=1, defaults={
        "route": "canonical", "sending_enabled": True, "barrier_at": activated, "copied_at": activated,
        "reconciled_at": activated, "activated_at": activated, "snapshot": {"_verified": {}}})
    _decide()
    gate = NotificationCutover.objects.get(pk=1)
    assert gate.activated_at == activated and "_install_branch" not in gate.snapshot
