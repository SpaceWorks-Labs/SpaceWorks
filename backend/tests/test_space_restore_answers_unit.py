"""Answers a person changed after the backup stay as they are now, sealed, without a database (round 7 of decision 2348)."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.backup import space_restore_acts as acts
from apps.backup import space_restore_answers as answers
from apps.backup import space_restore_skips as skips
from apps.backup import space_restore_withdrawals as withdrawals
from apps.backup.space_restore_plan import SpaceArchive, file_name
from apps.backup.space_restore_stale import StaleRows

SPACE = SimpleNamespace(pk=1)
SNAPSHOT = datetime(2026, 1, 15, tzinfo=UTC)
BEFORE, SINCE = datetime(2026, 1, 1, tzinfo=UTC).isoformat(), datetime(2026, 2, 1, tzinfo=UTC).isoformat()
STAFF = 99
PLACE, APPLICATION, ROLE, DERIVED = answers.REGISTRATION, answers.APPLICATION, answers.ROLE, answers.DERIVED
RESPONSE, REVISION, ANSWER, MEMBER = answers.RESPONSE, answers.RESPONSE_REVISION, answers.ANSWER, withdrawals.MEMBERSHIP


def _row(label, **values):
    fields = {}
    for field in apps.get_model(label)._meta.local_fields:
        if field.serialize and not field.primary_key:
            default = field.get_default() if field.has_default() else ("" if not field.null else None)
            fields[field.name] = default if isinstance(default, (str, int, bool, list, dict, type(None))) else str(default)
    assert not values.keys() - fields.keys()
    return {**fields, **values}


@pytest.fixture
def restore(tmp_path, monkeypatch):
    """``run(backup, live, audit)`` with audit = [(label, pk, action, actor)] written after the backup."""
    def run(backup, live, audit=(), snapshot=SNAPSHOT.isoformat()):
        (tmp_path / "tenant").mkdir(exist_ok=True)
        (tmp_path / "manifest.json").write_text(
            json.dumps({"scope": "makerspace", "makerspace_id": 1, "snapshot_at": snapshot}))
        for label, rows in backup.items():
            (tmp_path / "tenant" / file_name(label)).write_text(
                json.dumps([{"pk": pk, "fields": fields} for pk, fields in rows.items()]))

        def matches(pk, fields, only):
            for name, wanted in only.children:
                name, _, how = name.partition("__")
                value = pk if name == "pk" else fields[name.removesuffix("_id")]
                fits = {"": lambda: value == wanted, "in": lambda: value in wanted,
                        "gt": lambda: value is not None and datetime.fromisoformat(value) > wanted}[how]()
                if not fits:
                    return False
            return True

        def recorded(_space, label, actions, since=None):
            assert since == SNAPSHOT
            return [{"target_id": str(pk), "action": action, "actor_id": actor, "created_at": SINCE, "meta": {}}
                    for of, pk, action, actor in audit if of == label and action in actions]

        monkeypatch.setattr(withdrawals, "stored_rows", lambda label, _space, only: {
            pk: {"pk": pk, "fields": fields} for pk, fields in live.get(label, {}).items() if matches(pk, fields, only)})
        monkeypatch.setattr(acts, "acts", recorded)
        monkeypatch.setattr(acts, "same_person", lambda actor, user: actor is not None and actor == user)
        archive, found = SpaceArchive(tmp_path), StaleRows()
        answers.keep_answers(SPACE, archive, found)
        walk = skips.ArchiveSkips(stale=found)
        walk._unavailable_users = set()
        back = {label: {} for label in backup}
        for label in backup:
            for record in archive.rows(label):
                if admitted := walk.admit(apps.get_model(label), record):
                    back[label][int(record["pk"])] = admitted["fields"]
        return back, {row["label"]: row["count"] for row in found.report()["withdrawals_kept"]}
    return run


@pytest.mark.parametrize("label, action, column", [
    (PLACE, "event.registration_answers_edited", "custom_answers"),
    (ROLE, "event.programme.role.edit", "answers"),
    (ROLE, "event.programme.role.submit", "answers"),
])
def test_only_the_persons_own_last_edit_decides(restore, label, action, column):
    old = {pk: _row(label, event=3, member=pk, **{column: "sealed:old"}) for pk in (1, 2, 3, 4)}
    live = {pk: {**row, column: "sealed:new", "version": 7} for pk, row in old.items()}
    live[3]["member"] = 30  # the ticket went to somebody else, who wrote these answers
    back, counts = restore({label: old}, {label: live}, [
        (label, 1, action, STAFF), (label, 1, action, 1), (label, 2, action, 2), (label, 2, action, STAFF),
        (label, 3, action, 30)])
    assert {pk: row[column] for pk, row in back[label].items()} == {
        1: "sealed:new", 2: "sealed:old", 3: "sealed:old", 4: "sealed:old"}
    assert back[label][1]["version"] == 7 and counts == {label: 1}


def test_an_application_saved_since_brings_its_birth_dates_and_the_others_keep_theirs(restore):
    old = {pk: _row(APPLICATION, member=pk, answers_snapshot="sealed:old", answers_changed_at=BEFORE) for pk in (1, 2)}
    live = {1: {**old[1], "answers_snapshot": "sealed:new", "answers_changed_at": SINCE}, 2: old[2]}
    birth = {pk: _row(DERIVED, application=who, source_dob_envelope=f"old-{pk}") for pk, who in ((5, 1), (6, 1), (7, 2))}
    now = {5: {**birth[5], "source_dob_envelope": "new-5"}, 7: {**birth[7], "source_dob_envelope": "new-7"},
           8: _row(DERIVED, application=1, source_dob_envelope="new-8"), 9: _row(DERIVED, application=2)}
    back, counts = restore({APPLICATION: old, DERIVED: birth}, {APPLICATION: live, DERIVED: now})
    assert [back[APPLICATION][pk]["answers_snapshot"] for pk in (1, 2)] == ["sealed:new", "sealed:old"]
    assert {pk: row["source_dob_envelope"] for pk, row in back[DERIVED].items()} == {5: "new-5", 7: "old-7", 8: "new-8"}
    assert counts == {APPLICATION: 1}


def test_a_stage_form_sent_again_stays_with_its_new_revision(restore):
    old = {pk: _row(RESPONSE, owner_member=pk, state="submitted", form_revision=1, current_submitted_revision=pk,
                    answers_snapshot="sealed:old") for pk in (1, 2, 3)}
    first = {pk: _row(REVISION, response=pk, revision=1, submitted_by=pk) for pk in (1, 2, 3)}
    live = {pk: {**row, "answers_snapshot": "sealed:new", "current_submitted_revision": 10 + pk} for pk, row in old.items()}
    live[3]["form_revision"] = 2  # the form itself changed; its older version comes back
    sent = {**first, 11: _row(REVISION, response=1, revision=2, submitted_by=1),
            12: _row(REVISION, response=2, revision=2, submitted_by=STAFF), 13: _row(REVISION, response=3, submitted_by=3)}
    back, counts = restore({RESPONSE: old, REVISION: first}, {RESPONSE: live, REVISION: sent})
    assert {pk: (row["answers_snapshot"], row["current_submitted_revision"]) for pk, row in back[RESPONSE].items()} == {
        1: ("sealed:new", 11), 2: ("sealed:old", 2), 3: ("sealed:old", 3)}
    assert set(back[REVISION]) == {1, 2, 3, 11} and counts == {RESPONSE: 1}


def test_a_members_own_answers_stay_and_those_staff_wrote_follow_the_backup(restore):
    def answer(who, key, source="member", when=BEFORE, value="sealed:old"):
        return _row(ANSWER, membership=who, question_key=key, source=source, updated_at=when, value=value)

    new = {"when": SINCE, "value": "sealed:new"}
    back, counts = restore(
        {MEMBER: {1: _row(MEMBER, user=1)}, ANSWER: {1: answer(1, "a"), 2: answer(1, "b"), 3: answer(1, "c"), 4: answer(1, "d")}},
        {ANSWER: {1: answer(1, "a", **new), 2: answer(1, "b", "staff", **new), 30: answer(1, "c", "renewal", **new),
                  4: answer(1, "d"), 5: answer(1, "e", **new), 6: answer(2, "a", **new)}})  # 2 joined since
    assert {pk: row["value"] for pk, row in back[ANSWER].items()} == {
        1: "sealed:new", 2: "sealed:old", 4: "sealed:old", 30: "sealed:new", 5: "sealed:new"}
    assert counts == {ANSWER: 3}


def test_a_membership_application_answered_again_keeps_the_present_text(restore):
    label = answers.REQUEST
    old = {pk: _row(label, user=pk, application_answers="sealed:old") for pk in (1, 2)}
    live = {pk: {**row, "application_answers": "sealed:new"} for pk, row in old.items()}
    back, counts = restore({label: old}, {label: live}, [
        (label, 1, "membership.answers_changed", 1), (label, 2, "membership.answers_changed", STAFF)])
    assert [back[label][pk]["application_answers"] for pk in (1, 2)] == ["sealed:new", "sealed:old"]
    assert counts == {label: 1}


def test_a_backup_without_its_time_decides_every_answer_itself(restore):
    old = _row(PLACE, event=3, member=1, custom_answers="sealed:old")
    back, counts = restore({PLACE: {1: old}}, {PLACE: {1: {**old, "custom_answers": "sealed:new"}}},
                           [(PLACE, 1, "event.registration_answers_edited", 1)], snapshot="")
    assert back[PLACE][1] == old and counts == {}
