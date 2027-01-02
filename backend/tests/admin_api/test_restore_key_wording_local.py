"""A server without a restore key says what to do, not which setting is empty (persona-fx-backup F3)."""
import json
from types import SimpleNamespace

import pytest

from apps.backup import space_extract, space_restore_staging, views_drills
from apps.backup.space_restore_plan import SpaceRestoreError

WHAT_TO_DO = "Run the installer again and choose Update"


def test_a_one_space_restore_names_the_next_step(settings):
    settings.TENANT_MIGRATION_AGE_IDENTITY_FILE = settings.TENANT_MIGRATION_AGE_RECIPIENT = ""
    with pytest.raises(SpaceRestoreError, match=WHAT_TO_DO) as refused:
        space_restore_staging.require_server_identity()
    assert refused.value.code == "server_identity_missing" and "TENANT_" not in str(refused.value)


def test_taking_one_space_from_a_platform_backup_names_the_next_step(monkeypatch, tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({}), encoding="utf-8")
    monkeypatch.setattr("apps.accounts.platform_authority.is_platform_superadmin", lambda _actor: True)
    monkeypatch.setattr(space_extract, "_validated_source", lambda source, _space: source)
    monkeypatch.setattr(space_extract.age_recipients, "selection_for", lambda _archive: ["only-the-space-key"])
    with pytest.raises(SpaceRestoreError, match=WHAT_TO_DO):
        space_extract.extract_space_restore_point(object(), tmp_path, SimpleNamespace(pk=1))


def test_a_drill_names_the_next_step(monkeypatch):
    monkeypatch.setattr(views_drills, "get_object_or_404", lambda _model, pk: SimpleNamespace(pk=pk))
    monkeypatch.setattr(views_drills, "drills_configured", lambda: False)
    with pytest.raises(views_drills.DrillConflict, match=WHAT_TO_DO):
        views_drills.RestoreDrillListView().post(SimpleNamespace(data={"makerspace_id": 4}))
