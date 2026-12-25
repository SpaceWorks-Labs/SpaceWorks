"""The draft of the decisions file, and the refusal of an empty choice, without a database (decision 2318)."""
from contextlib import contextmanager
import io
import json
import os
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.tenant_migration import archive_stream, decisions_draft, import_staging, selfhost_move_import, services_import_job
from apps.tenant_migration.selfhost_move_import import SelfHostImportError

PEOPLE = [
    {"id": 12, "email": "meera@example.test", "display_name": "Meera Nair", "username": "meera.nair"},
    {"id": 13, "email": None, "display_name": "Walk-in", "username": "walkin-13"},
]


@pytest.fixture
def archive(tmp_path, monkeypatch):
    path = tmp_path / "move.tar.age"
    path.write_bytes(b"encrypted")

    @contextmanager
    def opened(_path, **_kwargs):
        yield tmp_path, frozenset()

    monkeypatch.setattr(import_staging, "decrypted_archive", opened)
    monkeypatch.setattr(archive_stream, "PortableArchive", lambda root: SimpleNamespace(
        root=root, rows=lambda _label: iter(PEOPLE), json=lambda name: json.loads((root / name).read_text("utf-8"))))
    monkeypatch.setattr(services_import_job, "_require_superadmin", lambda actor: None)
    monkeypatch.setattr(decisions_draft, "refuse_aborted_archive", lambda digest: None)
    return path


def _write(archive, target):
    return decisions_draft.write_decisions_draft(object(), archive, decisions_draft.sha256_file(archive), target)


def test_the_draft_has_every_person_with_empty_choices_and_no_personal_text(archive, tmp_path):
    target = tmp_path / "decisions.json"
    assert _write(archive, target) == (2, [])
    text = target.read_text(encoding="utf-8")
    assert json.loads(text)[0] == {
        "source_user_id": "12", "masked_email": "m***@example.test", "identity_resolution": "",
        "membership_disposition": "", "target_user_id": None, "grant_staff_roles": None}
    assert [row["source_user_id"] for row in json.loads(text)] == ["12", "13"]
    assert not any(private in text for private in ("Meera", "Nair", "meera", "Walk-in", "walkin"))
    if os.name != "nt":
        assert target.stat().st_mode & 0o777 == 0o600


def test_the_file_is_asked_for_with_owner_only_access(archive, tmp_path, monkeypatch):
    asked, real, target = [], os.open, tmp_path / "decisions.json"

    def spy(path, flags, mode=0o777, **kwargs):
        if str(path) == str(target):
            asked.append((flags, mode))
        return real(path, flags, mode, **kwargs)

    monkeypatch.setattr(decisions_draft.os, "open", spy)
    _write(archive, target)
    assert [mode for _flags, mode in asked] == [0o600] and asked[0][0] & os.O_EXCL


def test_a_file_that_is_there_stays_as_it_is(archive, tmp_path):
    target = tmp_path / "decisions.json"
    target.write_text("mine", encoding="utf-8")
    with pytest.raises(SelfHostImportError) as refused:
        _write(archive, target)
    assert refused.value.code == "draft_exists" and target.read_text(encoding="utf-8") == "mine"


def test_a_wrong_checksum_writes_nothing(archive, tmp_path):
    with pytest.raises(SelfHostImportError) as refused:
        decisions_draft.write_decisions_draft(object(), archive, "f" * 64, tmp_path / "decisions.json")
    assert refused.value.code == "archive_mismatch" and not (tmp_path / "decisions.json").exists()


def test_an_untouched_draft_is_refused_before_anything_is_copied(archive, tmp_path, settings, monkeypatch):
    settings.BACKUP_OPS_DIR = str(tmp_path / "ops")
    monkeypatch.setattr(selfhost_move_import, "refuse_aborted_archive", lambda digest: None)
    _write(archive, tmp_path / "decisions.json")
    draft = json.loads((tmp_path / "decisions.json").read_text(encoding="utf-8"))
    with pytest.raises(SelfHostImportError) as refused:
        selfhost_move_import.import_selfhost_move(object(), archive, "0" * 64, decisions=draft)
    assert refused.value.code == "decisions_incomplete"
    assert "12 (identity_resolution, membership_disposition); 13 (" in str(refused.value)
    assert not (tmp_path / "ops").exists()


NEW = {"source_user_id": "12", "identity_resolution": "create_walk_in", "membership_disposition": "import_membership"}
LINKED = {**NEW, "identity_resolution": "link_existing", "target_user_id": 7}


@pytest.mark.parametrize("item, missing", [
    (NEW, None), ({**NEW, "target_user_id": None, "grant_staff_roles": None, "masked_email": "m***@x.test"}, None),
    (LINKED, None), ({**LINKED, "grant_staff_roles": False}, None),
    ({**LINKED, "grant_staff_roles": None}, "grant_staff_roles"), ({**LINKED, "target_user_id": None}, "target_user_id"),
    ({**NEW, "membership_disposition": ""}, "membership_disposition"),
    ({**NEW, "identity_resolution": "link"}, "identity_resolution"),
])
def test_the_refusal_names_the_person_and_the_choice(item, missing):
    if missing is None:
        decisions_draft.require_complete_decisions([item])
        return
    with pytest.raises(SelfHostImportError, match=rf"12 \({missing}\)"):
        decisions_draft.require_complete_decisions([item])


@pytest.mark.parametrize("signs_in, advice", [
    (["12"], "Only 12 signs in with it: link that one, if any, and choose create_walk_in for the rest."),
    ([], "Link at most one of them, and choose create_walk_in for the rest."),
])
def test_two_people_with_one_address_are_told_apart_and_nothing_is_proposed(
        archive, tmp_path, monkeypatch, signs_in, advice):
    monkeypatch.setitem(PEOPLE[1], "email", "Meera@example.test")
    if signs_in:
        (tmp_path / "global").mkdir()
        (tmp_path / "global" / "credentials.json").write_text(json.dumps(
            {"version": 1, "entries": [{"source_user_id": number, "envelope": "x"} for number in signs_in]}), "utf-8")
    monkeypatch.setattr("apps.accounts.models.User.objects", SimpleNamespace(
        filter=lambda **_kwargs: SimpleNamespace(first=lambda: object())))
    out, target = io.StringIO(), tmp_path / "decisions.json"
    call_command("import_portable_tenant_dump", "--archive", str(archive), "--sha256",
                 decisions_draft.sha256_file(archive), "--actor-id", "1", "--decisions-draft", str(target), stdout=out)
    assert f"Entries 12, 13 have the same address. {advice}" in out.getvalue()
    assert "eera@" not in out.getvalue()
    assert [row["target_user_id"] for row in json.loads(target.read_text(encoding="utf-8"))] == [None, None]


@pytest.mark.parametrize("second, code, words", [
    ({**LINKED, "source_user_id": "15", "target_user_id": "7"}, "decisions_account_twice",
     "Entries 12, 15 all link to account 7"),
    (NEW, "decisions_person_twice", "more than once: 12"),
])
def test_a_repeated_account_or_person_is_refused_before_anything_is_copied(
        archive, tmp_path, settings, monkeypatch, second, code, words):
    settings.BACKUP_OPS_DIR = str(tmp_path / "ops")
    monkeypatch.setattr(selfhost_move_import, "refuse_aborted_archive", lambda digest: None)
    with pytest.raises(SelfHostImportError, match=words) as refused:
        selfhost_move_import.import_selfhost_move(object(), archive, "0" * 64, decisions=[LINKED, second])
    assert refused.value.code == code and not (tmp_path / "ops").exists()


def test_a_long_list_is_cut_and_counted():
    rows = [{**NEW, "source_user_id": str(number), "identity_resolution": ""} for number in range(1, 24)]
    with pytest.raises(SelfHostImportError, match=r"; \+3\. Nothing was imported"):
        decisions_draft.require_complete_decisions(rows)


@pytest.mark.parametrize("extra", [["--retry", "00000000-0000-0000-0000-000000000001"], ["--slug", "lab"],
                                   ["--decisions", "x.json"], ["--no-activate"]])
def test_the_draft_goes_with_no_other_choice(archive, tmp_path, extra):
    with pytest.raises(CommandError, match="imports nothing|leave out --slug"):
        call_command("import_portable_tenant_dump", "--archive", str(archive), "--sha256", "0" * 64, "--actor-id", "1",
                     "--decisions-draft", str(tmp_path / "d.json"), *extra, stdout=io.StringIO())
