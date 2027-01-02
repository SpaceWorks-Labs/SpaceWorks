"""The draft of the decisions file, and every check of the filled-in file, without a database (2318, 2340)."""
from contextlib import contextmanager
import io
import json
import os
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.tenant_migration import (
    archive_stream, decisions_check, decisions_draft, import_staging, portable_people, selfhost_move_import,
    services_import_job,
)
from apps.tenant_migration.selfhost_move_import import SelfHostImportError

PEOPLE = [
    {"id": 12, "email": "meera@example.test", "display_name": "Meera Nair", "username": "meera.nair"},
    {"id": 13, "email": None, "display_name": "Walk-in", "username": "walkin-13"},
]


def _accounts_here(monkeypatch, addresses):
    """What the query for the linked accounts returns; the comparison itself is the real one."""
    from apps.accounts.models import User

    monkeypatch.setattr(User._base_manager, "filter", lambda pk__in: SimpleNamespace(values_list=lambda *_names: [
        (pk, address) for pk, address in addresses.items() if pk in pk__in]))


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
    for module in (decisions_draft, decisions_check):
        monkeypatch.setattr(module, "address_holders", lambda rows: {})
    monkeypatch.setattr(decisions_check, "usable_accounts", lambda ids: {7})
    _accounts_here(monkeypatch, {7: "Meera@Example.test"})  # capitals make no difference
    monkeypatch.setattr(selfhost_move_import, "refuse_aborted_archive", lambda digest: None)
    monkeypatch.setattr(selfhost_move_import, "refuse_second_copy", lambda digest, **_more: None)
    return path


def _write(archive, target):
    return decisions_draft.write_decisions_draft(object(), archive, decisions_draft.sha256_file(archive), target)


def test_the_draft_has_every_person_with_empty_choices_and_no_personal_text(archive, tmp_path):
    target = tmp_path / "decisions.json"
    assert _write(archive, target) == (2, [])
    text = target.read_text(encoding="utf-8")
    draft = json.loads(text)
    assert draft["archive"] == decisions_draft.sha256_file(archive)
    assert draft["people"][0] == {
        "source_user_id": "12", "masked_email": "m***@example.test", "identity_resolution": "",
        "membership_disposition": "", "target_user_id": None, "grant_staff_roles": None, "without_address": False,
        "other_address": False}
    assert [row["source_user_id"] for row in draft["people"]] == ["12", "13"]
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


NEW = {"source_user_id": "12", "masked_email": "m***@example.test", "identity_resolution": "create_walk_in",
       "membership_disposition": "import_membership"}
OTHER = {**NEW, "source_user_id": "13", "masked_email": ""}
LINKED = {**NEW, "identity_resolution": "link_existing", "target_user_id": 7, "grant_staff_roles": False}


def _check(archive, *people):
    digest = decisions_draft.sha256_file(archive)
    return decisions_check.checked_decisions({"archive": digest, "people": list(people)}, archive, digest)


def _refused(archive, *people):
    with pytest.raises(SelfHostImportError) as refused:
        _check(archive, *people)
    return refused.value


def test_an_untouched_draft_is_refused_before_anything_is_copied(archive, tmp_path, settings):
    settings.BACKUP_OPS_DIR = str(tmp_path / "ops")
    _write(archive, tmp_path / "decisions.json")
    draft = decisions_check.read_decisions(tmp_path / "decisions.json")
    with pytest.raises(SelfHostImportError) as refused:
        selfhost_move_import.import_selfhost_move(object(), archive, draft["archive"], decisions=draft)
    assert refused.value.code == "decisions_refused"
    assert "\n- Entry 12: write link_existing or create_walk_in" in str(refused.value)
    assert "\n- Entry 13: write link_existing" in str(refused.value)
    assert not (tmp_path / "ops").exists()


def test_a_filled_in_file_gives_the_decisions_to_store(archive):
    stored = _check(archive, {**LINKED, "target_user_id": "7"}, {**OTHER, "target_user_id": None, "grant_staff_roles": None})
    assert [(row["source_user_id"], row.get("target_user_id"), row["without_address"]) for row in stored] == [
        ("12", 7, False), ("13", None, False)]


@pytest.mark.parametrize("entry, words", [
    ({**LINKED, "grant_staff_roles": None}, "Entry 12: grant_staff_roles is true or false"),
    ({**LINKED, "target_user_id": None}, "Entry 12: target_user_id is the number"),
    ({**LINKED, "target_user_id": "ada"}, "Entry 12: target_user_id is the number"),
    ({**LINKED, "target_user_id": True}, "Entry 12: target_user_id is the number"),
    ({**LINKED, "target_user_id": 8}, "Entry 12: account 8 is not a person's account here"),
    ({**LINKED, "without_address": True}, "Entry 12: without_address is true or false, and true only"),
    ({**NEW, "other_address": True}, "Entry 12: other_address is true or false, and true only for link_existing"),
    ({**NEW, "target_user_id": 7}, "Entry 12: target_user_id is the number"),
    ({**NEW, "grant_staff_roles": True}, "Entry 12: grant_staff_roles is true or false"),
    ({**NEW, "membership_disposition": ""}, "Entry 12: write import_membership or no_membership"),
    ({**NEW, "identity_resolution": "link"}, "Entry 12: write link_existing or create_walk_in"),
    ({**NEW, "masked_email": "x***@example.test"}, "Entry 12: masked_email is not the address of this person"),
    ({key: value for key, value in LINKED.items() if key != "masked_email"}, "Entry 12: masked_email is not"),
    ({**NEW, "source_user_id": "99"}, "Entry 99 is nobody in this archive"),
    ({**NEW, "source_user_id": None}, "The entry at place 1: source_user_id must be"),
])
def test_each_mistake_is_named_with_its_entry_and_what_to_write(archive, entry, words):
    refused = _refused(archive, entry, OTHER)
    assert refused.code == "decisions_refused" and words in str(refused), str(refused)
    assert "example.test" not in str(refused)


SWAPPED = [{**LINKED, "target_user_id": 8}, {**LINKED, "source_user_id": "13", "target_user_id": 7}]


@pytest.mark.parametrize("accounts, people, refused", [
    ({7: "adam@example.test"}, [LINKED, OTHER], ["12"]),                                    # another account
    ({7: ""}, [LINKED, OTHER], ["12"]),                                                     # an account without address
    ({7: "meera@example.test", 8: "mina@example.test"}, SWAPPED, ["12", "13"]),              # one masked address, swapped
    ({7: "x@example.test"}, [NEW, {**LINKED, "source_user_id": "13", "masked_email": ""}], ["13"]),  # none in the archive
])
def test_a_link_to_another_address_needs_an_explicit_yes(archive, monkeypatch, accounts, people, refused):
    if people is SWAPPED:
        monkeypatch.setitem(PEOPLE[1], "email", "mina@example.test")
    _accounts_here(monkeypatch, accounts)
    monkeypatch.setattr(decisions_check, "usable_accounts", lambda ids: set(accounts))
    text = str(_refused(archive, *people))
    assert text.count("here has another address") == len(refused) and "@" not in text
    assert all(f"Entry {number}: account" in text for number in refused)
    confirmed = [{**entry, "other_address": True} if entry["identity_resolution"] == "link_existing" else entry
                 for entry in people]
    assert len(_check(archive, *confirmed)) == 2


def test_the_console_refuses_the_same_link_by_archived_id(monkeypatch):
    from apps.tenant_migration.protocol_errors import AddressDiffers
    from apps.tenant_migration.views_common import protocol_error

    _accounts_here(monkeypatch, {7: "adam@example.test"})
    people = {str(row["id"]): row for row in PEOPLE}
    assert decisions_check.address_differences([LINKED, OTHER], people) == ["12"]
    assert decisions_check.address_differences([{**LINKED, "other_address": True}, OTHER], people) == []
    answer = protocol_error(AddressDiffers(["12"]))
    assert (answer.status_code, answer.data["code"], answer.data["address_differs"]) == (400, "address_differs", ["12"])


def test_all_mistakes_are_said_at_once(archive):
    text = str(_refused(archive, {**LINKED, "target_user_id": "ada"}, {**NEW, "source_user_id": "99"}))
    assert "Entry 12: target_user_id" in text and "Entry 99 is nobody" in text and "no entry for 13" in text


def test_a_draft_of_another_archive_joins_nobody(archive):
    digest = decisions_draft.sha256_file(archive)
    with pytest.raises(SelfHostImportError) as refused:
        decisions_check.checked_decisions({"archive": "b" * 64, "people": [LINKED, OTHER]}, archive, digest)
    assert refused.value.code == "decisions_other_archive"
    with pytest.raises(SelfHostImportError) as refused:  # a bare list does not say which archive it is for
        decisions_check.checked_decisions([LINKED, OTHER], archive, digest)
    assert refused.value.code == "decisions_other_archive"
    assert len(decisions_check.checked_decisions([NEW, OTHER], archive, digest)) == 2  # links nobody


def _signs_in(tmp_path, *numbers):
    (tmp_path / "global").mkdir()
    (tmp_path / "global" / "credentials.json").write_text(json.dumps(
        {"version": 1, "entries": [{"source_user_id": number, "envelope": "x"} for number in numbers]}), "utf-8")


def test_an_address_that_an_account_here_uses_names_both_ways_on(archive, tmp_path, monkeypatch):
    _signs_in(tmp_path, "12")
    monkeypatch.setattr(decisions_check, "address_holders",
                        lambda rows: {str(row["id"]): (4, False) for row in rows if row["email"]})
    text = str(_refused(archive, NEW, OTHER))
    assert "Entry 12: account 4 here has the same address (never confirmed)" in text and "without_address" in text
    stored = _check(archive, {**NEW, "without_address": True}, OTHER)
    assert stored[0]["without_address"] is True


def test_an_import_without_a_file_names_every_such_entry(archive, tmp_path, monkeypatch):
    _signs_in(tmp_path, "12")
    monkeypatch.setattr("apps.tenant_migration.services_import_staging.rows_archive_path", lambda job: archive)
    job = SimpleNamespace(archive_path=str(archive))
    assert len(selfhost_move_import.default_decisions(job)) == 2
    monkeypatch.setattr(decisions_check, "address_holders", lambda rows: {str(row["id"]): (4, True) for row in rows})
    with pytest.raises(SelfHostImportError, match="Entry 12: account 4 here") as refused:
        selfhost_move_import.default_decisions(job)
    assert "Entry 13" not in str(refused.value)


def test_the_last_check_names_the_entry_too(monkeypatch):
    """The same refusal inside the import, for an account that got the address in the meantime."""
    class Holders:
        annotate = filter = values_list = lambda self, *_args, **_kwargs: self

        def first(self):
            return 4, None

    monkeypatch.setattr(portable_people, "User", SimpleNamespace(_base_manager=Holders()))
    with pytest.raises(portable_people.IdentityResolutionError, match=r"Entry 12: account 4 here .*never confirmed"):
        portable_people.create_signing_person({"id": "12", "email": "meera@example.test"}, 90)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])
def test_a_file_saved_by_notepad_is_read(tmp_path, encoding):
    path = tmp_path / "decisions.json"
    path.write_text('{"people": []}', encoding=encoding)
    assert decisions_check.read_decisions(path) == {"people": []}


@pytest.mark.parametrize("data, words", [
    # Python 3.12 names the line after the extra comma, newer versions the comma itself; the words fit both.
    (b'{"people": [\n  {"a": 1},\n]}', "at line [23], often a missing or extra comma there or just before it"), (b"\xe4\xf6", "Save it as UTF-8"),
])
def test_a_file_that_cannot_be_read_says_why(tmp_path, data, words):
    (tmp_path / "decisions.json").write_bytes(data)
    with pytest.raises(SelfHostImportError, match=words) as refused:
        decisions_check.read_decisions(tmp_path / "decisions.json")
    assert refused.value.code == "decisions_unreadable"


def test_a_database_error_never_reaches_the_operator(archive, tmp_path, monkeypatch):
    from django.db import IntegrityError

    def broken(*_args, **_kwargs):
        raise IntegrityError("Key (email)=(meera@example.test) already exists")

    monkeypatch.setattr("apps.accounts.models.User.objects", SimpleNamespace(
        filter=lambda **_kwargs: SimpleNamespace(first=lambda: object())))
    monkeypatch.setattr(selfhost_move_import, "refuse_second_copy", broken)
    with pytest.raises(CommandError, match="database_error") as refused:
        call_command("import_portable_tenant_dump", "--archive", str(archive), "--sha256", "0" * 64, "--actor-id", "1",
                     stdout=io.StringIO())
    assert "meera" not in str(refused.value) and "Key" not in str(refused.value)


@pytest.mark.parametrize("signs_in, advice", [
    (["12"], "Only 12 signs in with it: link that one, if any, and choose create_walk_in for the rest."),
    ([], "Link at most one of them, and choose create_walk_in for the rest."),
])
def test_two_people_with_one_address_are_told_apart_and_nothing_is_proposed(
        archive, tmp_path, monkeypatch, signs_in, advice):
    monkeypatch.setitem(PEOPLE[1], "email", "Meera@example.test")
    if signs_in:
        _signs_in(tmp_path, *signs_in)
    monkeypatch.setattr("apps.accounts.models.User.objects", SimpleNamespace(
        filter=lambda **_kwargs: SimpleNamespace(first=lambda: object())))
    out, target = io.StringIO(), tmp_path / "decisions.json"
    call_command("import_portable_tenant_dump", "--archive", str(archive), "--sha256",
                 decisions_draft.sha256_file(archive), "--actor-id", "1", "--decisions-draft", str(target), stdout=out)
    assert f"Entries 12, 13 have the same address. {advice}" in out.getvalue()
    assert "eera@" not in out.getvalue()
    assert [row["target_user_id"] for row in json.loads(target.read_text(encoding="utf-8"))["people"]] == [None, None]


def test_a_repeated_account_or_person_is_named(archive, monkeypatch):
    text = str(_refused(archive, LINKED, {**LINKED, "source_user_id": "13", "masked_email": "", "target_user_id": "7"}))
    assert "Entries 12, 13 link to the same account 7" in text
    assert "Entry 12 is there more than once" in str(_refused(archive, NEW, NEW, OTHER))


def test_a_long_list_is_cut_and_counted(archive):
    rows = [{**NEW, "source_user_id": str(number), "identity_resolution": ""} for number in range(100, 123)]
    assert str(_refused(archive, *rows, NEW, OTHER)).endswith("\n+26")  # 23 empty choices, and 23 who are nobody here


@pytest.mark.parametrize("extra", [["--retry", "00000000-0000-0000-0000-000000000001"], ["--slug", "lab"],
                                   ["--decisions", "x.json"], ["--no-activate"]])
def test_the_draft_goes_with_no_other_choice(archive, tmp_path, extra):
    with pytest.raises(CommandError, match="imports nothing|leave out --slug"):
        call_command("import_portable_tenant_dump", "--archive", str(archive), "--sha256", "0" * 64, "--actor-id", "1",
                     "--decisions-draft", str(tmp_path / "d.json"), *extra, stdout=io.StringIO())
