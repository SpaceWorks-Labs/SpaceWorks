"""A new server backs itself up from the first night; a server in use keeps its choice (decision 2110)."""
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.management import call_command

from apps.backup.models import PlatformBackupSettings
from apps.makerspaces.management.commands import setup_instance


@pytest.fixture
def server(monkeypatch, settings):
    """The real rule over stubbed queries: ``others`` is whether another superadmin exists."""
    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.BACKUP_AGE_RECIPIENT = "host", "age1test"
    state = SimpleNamespace(others=False, saved=[])
    found = SimpleNamespace(exclude=lambda pk: SimpleNamespace(exists=lambda: state.others))
    model = SimpleNamespace(objects=SimpleNamespace(filter=lambda is_superuser: found))
    monkeypatch.setattr(setup_instance, "get_user_model", lambda: model)
    monkeypatch.setattr(PlatformBackupSettings, "objects", SimpleNamespace(
        update_or_create=lambda pk, defaults: state.saved.append((pk, defaults))))
    return state


def test_a_new_server_gets_nightly_backups(server):
    assert setup_instance.switch_backups_on(SimpleNamespace(pk=1)) is True
    assert server.saved == [(1, {"automatic_backups_enabled": True})]


def test_a_server_with_a_superadmin_keeps_its_choice(server):
    server.others = True
    assert setup_instance.switch_backups_on(SimpleNamespace(pk=2)) is False and server.saved == []


@pytest.mark.parametrize("name, value", [("SPACEWORKS_DEPLOYMENT_MODE", "managed"), ("BACKUP_AGE_RECIPIENT", "")])
def test_the_provider_or_a_missing_key_leaves_them_off(server, settings, name, value):
    setattr(settings, name, value)
    assert setup_instance.switch_backups_on(SimpleNamespace(pk=1)) is False and server.saved == []


@pytest.mark.django_db
def test_setup_switches_on_a_row_the_scheduler_made_and_a_second_run_changes_nothing(settings):
    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.BACKUP_AGE_RECIPIENT = "host", "age1test"
    PlatformBackupSettings.objects.create(pk=1)
    out = StringIO()
    options = {"username": "first", "password": "a-long-test-password", "email": "o@example.test",
               "makerspace_name": "Backup Lab", "makerspace_slug": "backup-lab"}
    call_command("setup_instance", stdout=out, **options)
    assert PlatformBackupSettings.load().automatic_backups_enabled and "Automatic backups are on" in out.getvalue()
    PlatformBackupSettings.objects.update(automatic_backups_enabled=False)
    call_command("setup_instance", stdout=StringIO(), **options)
    assert not PlatformBackupSettings.load().automatic_backups_enabled
