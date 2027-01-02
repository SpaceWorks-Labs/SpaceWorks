from io import StringIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command, CommandError

from apps.accounts.models import User
from apps.makerspaces.management.commands import suggest_tombstones
from apps.makerspaces.models import Makerspace, MembershipApplicationFile


@pytest.mark.django_db
def test_recompute_retains_application_bytes_while_deletion_is_pending():
    space = Makerspace.objects.create(name="Recompute pending files", slug="recompute-pending-files")
    user = User.objects.create_user(username="pending-file-owner")
    MembershipApplicationFile.objects.create(
        makerspace=space, owner=user, question_id="document", actual_bytes=13, expected_bytes=13,
        declared_mime="image/png", object_key=f"application-files/{space.pk}/pending-delete",
        state=MembershipApplicationFile.State.DELETING,
    )

    call_command("recompute_storage", space.slug, stdout=StringIO())

    space.refresh_from_db()
    assert space.storage_bytes_used == 13


@pytest.mark.django_db
def test_failed_first_setup_rolls_back_a_generated_platform_account(monkeypatch):
    def fail_initial_configuration(actor):
        raise ValidationError("Unable to apply login settings.")

    monkeypatch.setattr("apps.accounts.login_methods_services.setup_login_methods_from_environment",
                        fail_initial_configuration)
    monkeypatch.delenv("SETUP_SUPERADMIN_PASSWORD", raising=False)
    with pytest.raises(CommandError, match="Unable to apply login settings"):
        call_command("setup_instance", username="setup-partial-root", stdout=StringIO())

    assert not User.objects.filter(username="setup-partial-root").exists()


def test_tombstone_suggestions_keep_an_app_enabled_by_a_legacy_module_alias(monkeypatch):
    rows = Mock()
    rows.all.return_value = [SimpleNamespace(enabled_modules=["printing"], enabled_features=[])]
    monkeypatch.setattr(suggest_tombstones, "Makerspace", SimpleNamespace(objects=rows))
    monkeypatch.setattr(suggest_tombstones, "MODULES", [SimpleNamespace(key="machine_service", app_label="machine_app")])
    monkeypatch.setattr(suggest_tombstones, "SEPARABLE_APPS", {"machine_app"})
    monkeypatch.setattr(suggest_tombstones, "tombstoned_app_labels", set)
    output = StringIO()

    suggest_tombstones.Command(stdout=output).handle()

    assert "Every separable app with a module key is in use." in output.getvalue()
