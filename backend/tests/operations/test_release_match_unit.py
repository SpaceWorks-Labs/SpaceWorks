"""A whole-server backup names the one release that restores it (superadmin-recovery F3); no database."""
import json
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.backup import import_preflight, release_match
from apps.backup.models import BackupArchive
from apps.backup.serializers import BackupArchiveSerializer, RestoreCreateSerializer

OLD, HERE, NEW = "1.0.0-main.7.abcdef012345", "1.0.1-main.9.abcdef012345", "1.0.1-main.10.abcdef012345"


def manifest(release, digest="a" * 64):
    return {"build": {"git_describe": release, "source_hash": digest}}


@pytest.fixture(autouse=True)
def this_server(monkeypatch):
    here = {"git_describe": HERE, "source_hash": "b" * 64}
    monkeypatch.setattr(release_match, "build_info", lambda: here)
    monkeypatch.setattr(import_preflight, "build_info", lambda: here)
    return here


def test_an_older_backup_needs_an_empty_server_and_a_newer_one_an_update():
    assert release_match.command_for(manifest(OLD)).endswith(f"| sh -s -- --version {OLD}")
    assert release_match.command_for(manifest(NEW)) == f"bash scripts/update.sh --version {NEW}"
    assert release_match.command_for(manifest(HERE, "b" * 64)) == ""


@pytest.mark.parametrize("value", [None, {}, {"build": None}, {"build": {"git_describe": 5}}, manifest("unknown", "unknown")])
def test_an_unknown_build_never_guesses(value):
    assert release_match.made_with(value) == "" and release_match.restores_here(value) is None
    assert release_match.command_for(value) == "" and ".spaceworks-version" in release_match.refusal(value)


def test_a_backup_from_before_1_0_is_told_it_cannot_come_back_here():
    text = release_match.refusal(manifest("unknown"))
    assert "before 1.0.0" in text and "docs/runbooks/restore.md" in text


def test_a_server_from_a_fork_is_told_how_to_install_its_own_release():
    assert "--repo owner/name" in release_match.refusal(manifest(OLD))
    assert "--repo" not in release_match.refusal(manifest(NEW))


def test_the_release_is_refused_before_the_key_names_are_read(monkeypatch, tmp_path):
    """Another release may name its keys differently, and only this refusal says which release to install."""
    for name in ("_validate_format", "_validate_signature"):
        monkeypatch.setattr(import_preflight, name, lambda _manifest: None)
    files = {"encrypted_file": b"x", "bundle": b"x", "manifest_file": json.dumps({"build_identity": manifest(OLD), **manifest(OLD)}).encode(),
             "continuity_secrets_file": b'{"A_NAME_FROM_ANOTHER_RELEASE": "x"}'}
    paths = {key: tmp_path / key for key in files}
    for key, body in files.items():
        paths[key].write_bytes(body)
    with pytest.raises(import_preflight.ImportPreflightError) as refused:
        import_preflight.validate_import_preflight(**paths)
    assert refused.value.reason == "source_build" and OLD in str(refused.value)


@pytest.mark.parametrize("scope,build,expected", [
    (BackupArchive.Scope.DEPLOYMENT, OLD, f"spaceworks-deployment-{OLD}-7.tar.age"),
    (BackupArchive.Scope.DEPLOYMENT, 'x"; evil', "spaceworks-deployment-7.tar.age"),
    (BackupArchive.Scope.MAKERSPACE, OLD, "spaceworks-makerspace-7.tar.age")])
def test_a_downloaded_backup_carries_its_release_in_its_name(monkeypatch, scope, build, expected):
    from apps.backup import views_archives
    row = SimpleNamespace(scope=scope, id=7, manifest=manifest(build))
    monkeypatch.setattr(views_archives, "open_download", lambda *_a: (row, SimpleNamespace(iter_chunks=lambda: iter(()))))
    response = views_archives.BackupArchiveDownloadView().get(None, 7, "token")
    assert response["Content-Disposition"] == f'attachment; filename="{expected}"'


def test_a_crafted_release_never_reaches_a_command():
    assert release_match.command_for(manifest("1.0.0-main.7.abcdef012345; rm -rf /")) == ""


def test_the_import_refusal_names_the_release_and_the_command():
    facts = {"build_identity": manifest(OLD), "build": manifest(OLD)["build"]}
    with pytest.raises(import_preflight.ImportPreflightError) as refused:
        import_preflight._validate_source_build(facts)
    assert refused.value.reason == "source_build"
    assert f"made with release {OLD}" in str(refused.value) and f"--version {OLD}" in str(refused.value)


def test_the_console_gets_release_and_command_for_whole_server_backups_only():
    row = SimpleNamespace(scope=BackupArchive.Scope.DEPLOYMENT, manifest=manifest(OLD))
    read = BackupArchiveSerializer()
    assert read.get_made_with_release(row) == OLD and read.get_restores_on_this_release(row) is False
    assert OLD in read.get_release_command(row)
    row.scope = BackupArchive.Scope.MAKERSPACE
    assert (read.get_made_with_release(row), read.get_restores_on_this_release(row), read.get_release_command(row)) \
        == ("", None, "")


def test_a_restore_that_cannot_work_is_refused_when_it_is_asked_for():
    check = RestoreCreateSerializer().validate_archive
    with pytest.raises(ValidationError, match=OLD):
        check(SimpleNamespace(manifest=manifest(OLD)))
    for fine in (manifest(HERE, "b" * 64), {}):
        assert check(SimpleNamespace(manifest=fine)).manifest == fine
