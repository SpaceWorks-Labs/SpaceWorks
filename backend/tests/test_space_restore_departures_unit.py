"""Decision 2366 without a database: who left or gave up their place by themselves stays out after a one-space restore."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.backup import space_restore_acts as acts
from apps.backup import space_restore_departures as departures
from apps.backup import space_restore_managers as managers
from apps.backup import space_restore_skips as skips
from apps.backup import space_restore_withdrawals as withdrawals
from apps.backup.space_restore_plan import SpaceArchive, file_name
from apps.backup.space_restore_stale import StaleRows

SPACE = SimpleNamespace(pk=1)
NOW = "2026-02-01T00:00:00Z"
THEN, AFTER = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 2, 1, 0, 0, 1, tzinfo=UTC)
MEMBER, PLACE, REQUEST = departures.MEMBERSHIP, departures.REGISTRATION, departures.REQUEST
STAFF = 99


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
    """``run(backup, live, audit)``: what comes back, the counts, and ``found``; audit = [(label, pk, action, actor, when[, meta])]."""
    def run(backup, live, audit=(), charges=()):
        (tmp_path / "tenant").mkdir(exist_ok=True)
        (tmp_path / "manifest.json").write_text(json.dumps({"scope": "makerspace", "makerspace_id": 1}))
        for label, rows in backup.items():
            (tmp_path / "tenant" / file_name(label)).write_text(
                json.dumps([{"pk": pk, "fields": fields} for pk, fields in rows.items()]))

        def matches(pk, fields, only):
            for name, wanted in only.children:
                name, _, how = name.partition("__")
                value = pk if name == "pk" else fields[name if name in fields else name.removesuffix("_id")]
                if not (value in wanted if how == "in" else value == wanted):
                    return False
            return True

        monkeypatch.setattr(withdrawals, "stored_rows", lambda label, _space, only: {
            pk: {"pk": pk, "fields": fields} for pk, fields in live.get(label, {}).items() if matches(pk, fields, only)})
        monkeypatch.setattr(acts, "acts", lambda _space, label, actions, since=None: [
            {"target_id": str(pk), "action": action, "actor_id": actor, "created_at": when, "meta": dict(*meta)}
            for of, pk, action, actor, when, *meta in audit if of == label and action in actions])
        monkeypatch.setattr(acts, "same_person", lambda actor, user: actor is not None and actor == user)
        monkeypatch.setattr(departures, "_payments", lambda _space, kinds, pks: {
            number for number, kind, subject in charges if kind in kinds and subject in pks})
        archive, found = SpaceArchive(tmp_path), StaleRows()
        departures.keep_departures(SPACE, archive, found)
        walk = skips.ArchiveSkips(stale=found)
        walk._unavailable_users = set()
        back = {label: {pk: walk.admit(apps.get_model(label), {"pk": pk, "fields": fields})["fields"]
                        for pk, fields in rows.items()} for label, rows in backup.items()}
        return back, {row["label"]: row["count"] for row in found.report()["withdrawals_kept"]}, found
    return run


def _left(old, by):
    return {**old, "status": "revoked", "revoked_at": NOW, "revoked_by": by, "can_refer": False}


def test_who_left_stays_out_and_whom_staff_removed_follows_the_backup(restore):
    old = {pk: _row(MEMBER, user=pk, status="active", track="community") for pk in (1, 2, 3, 4)}
    live = {1: _left(old[1], 1), 2: _left(old[2], STAFF), 3: old[3], 4: _left(old[4], 4)}
    card, session = departures.CARD, "presence.PresenceSession"
    cards = {pk: _row(card, membership=pk, printed_name="sealed") for pk in (1, 2)}
    codes = {pk: _row(departures.QR, target_type="member_card", target_id=pk, status="active") for pk in (1, 2)}
    asked = _row(REQUEST, user=1, state="awaiting_payment")
    here = _row(session, membership=1)
    back, counts, found = restore(
        {MEMBER: old, card: cards, departures.QR: codes, REQUEST: {1: asked, 2: {**asked, "user": 2}}, session: {1: here}},
        {MEMBER: live, card: {pk: {**row, "printed_name": "", "revoked_at": NOW, "revoked_reason": "membership_revoked"}
                              for pk, row in cards.items()},
         departures.QR: {pk: {**row, "status": "revoked", "revoked_at": NOW} for pk, row in codes.items()},
         REQUEST: {pk: {**asked, "user": pk, "state": "revoked", "decided_at": NOW} for pk in (1, 2)},
         session: {1: {**here, "ended_at": NOW, "ended_by": 1, "end_reason": "membership_revoked"}}},
        [(MEMBER, 1, "membership.left", 1, AFTER), (MEMBER, 2, "membership.revoked", STAFF, AFTER),
         (MEMBER, 4, "membership.revoked", 4, AFTER)],  # 4: two accounts of one person were merged
        [(70, "makerspace_membership", 1), (71, "makerspace_membership", 2), (72, "membership_request", 1)])
    assert {pk: row["status"] for pk, row in back[MEMBER].items()} == {1: "revoked", 2: "active", 3: "active", 4: "active"}
    assert (back[MEMBER][1]["revoked_at"], back[MEMBER][1]["revoked_by"], back[MEMBER][1]["can_refer"]) == (NOW, 1, False)
    assert back[MEMBER][2] == old[2]
    assert (back[card][1]["revoked_at"], back[card][1]["printed_name"]) == (NOW, "") and back[card][2] == cards[2]
    assert [back[departures.QR][pk]["status"] for pk in (1, 2)] == ["revoked", "active"]
    assert [back[REQUEST][pk]["state"] for pk in (1, 2)] == ["revoked", "awaiting_payment"]
    assert back[session][1]["ended_at"] == NOW
    assert counts == {MEMBER: 1, REQUEST: 1}
    assert found.explained == {70, 72}  # what they paid is no "payment without its subject"


def _cancelled(old):
    return {**old, "status": "cancelled", "status_before_cancel": old["status"], "cancelled_at": NOW, "version": 5}


CANCEL = "event.registration_cancelled"


def test_a_place_somebody_gave_up_stays_given_up(restore):
    old = {pk: _row(PLACE, event=3, member=pk, status="registered") for pk in (1, 2, 4, 5)}
    old[3] = _row(PLACE, event=3, member=3, status="waitlisted")
    old[6] = _row(PLACE, event=3, member=None, status="registered")
    live = {pk: _cancelled(row) for pk, row in old.items()}
    live[3] = {**old[3], "status": "registered", "version": 3}  # moved up into the free place
    live[40] = _row(PLACE, event=3, member=4, status="registered")  # 4 cancelled and came back under another number
    back, counts, found = restore({PLACE: old}, {PLACE: live}, [
        (PLACE, 1, CANCEL, 1, AFTER), (PLACE, 2, CANCEL, STAFF, AFTER), (PLACE, 4, CANCEL, 4, AFTER),
        (PLACE, 5, CANCEL, 5, THEN), (PLACE, 6, CANCEL, None, AFTER)],  # 5: an older cancellation, the last one was not theirs
        [(80, "event_registration", 1), (81, "event_deposit", 1), (82, "event_registration", 2)])
    assert {pk: row["status"] for pk, row in back[PLACE].items()} == {
        1: "cancelled", 2: "registered", 3: "waitlisted", 4: "registered", 5: "registered", 6: "registered"}
    assert (back[PLACE][1]["cancelled_at"], back[PLACE][1]["status_before_cancel"], back[PLACE][1]["version"]) == (
        NOW, "registered", 5)
    assert counts == {PLACE: 1} and found.explained == {80, 81}


def test_a_place_given_up_by_answering_no_stays_given_up(restore):
    replied, reply = "event.attendance.replied", "events.EventAttendanceReply"
    old = {pk: _row(PLACE, event=3, member=pk, status="registered") for pk in range(1, 7)}
    asked = _row(reply, registration=1)
    answers = [(1, 1, AFTER, "released"), (2, 2, AFTER, "due_case"), (3, STAFF, AFTER, "released"),
               (4, 4, THEN, "released"), (5, 5, AFTER, "left_to_staff")]  # 4: staff cancelled later; 5: staff decided
    back, counts, _found = restore(
        {PLACE: old, reply: {1: asked}},
        {PLACE: {pk: _cancelled(row) for pk, row in old.items()},
         reply: {1: {**asked, "answer": "no", "effect": "released", "replied_at": NOW}}},
        [(PLACE, pk, CANCEL, None, AFTER) for pk in old]
        + [(PLACE, pk, replied, actor, when, {"effect": effect}) for pk, actor, when, effect in answers])
    assert {pk for pk, row in back[PLACE].items() if row["status"] == "cancelled"} == {1, 2}
    assert (back[reply][1]["answer"], back[reply][1]["effect"]) == ("no", "released")
    assert counts == {PLACE: 2}


def test_who_left_the_crew_by_themselves_stays_out_of_it(restore):
    crew, withdrawn, removed = departures.CREW, "event.crew.withdrawn", "event.crew.removed"
    places = {pk: _row(PLACE, event=3, member=pk, status="registered", is_crew=True) for pk in (1, 2, 5)}
    rows = {pk: _row(crew, event=3, member=pk, state="approved", registration=pk if pk in places else None)
            for pk in (1, 2, 4, 5)}
    rows[3] = _row(crew, event=3, member=3, state="applied")
    live = {pk: {**row, "state": "withdrawn", "version": 2} for pk, row in rows.items()}
    live[2]["state"] = "removed"
    live[40] = _row(crew, event=3, member=4, state="applied")  # 4 left and signed up again
    back, counts, _found = restore({PLACE: places, crew: rows}, {PLACE: {pk: _cancelled(row) for pk, row in places.items()}, crew: live}, [
        *((PLACE, pk, CANCEL, None, AFTER) for pk in places),
        (crew, 1, withdrawn, 1, AFTER), (crew, 2, removed, STAFF, AFTER), (crew, 3, withdrawn, 3, AFTER),
        (crew, 4, withdrawn, 4, AFTER), (crew, 5, withdrawn, 5, THEN)])  # 5: staff ended a later place of theirs
    assert {pk: row["state"] for pk, row in back[crew].items()} == {
        1: "withdrawn", 2: "approved", 3: "withdrawn", 4: "approved", 5: "withdrawn"}
    assert {pk: row["status"] for pk, row in back[PLACE].items()} == {1: "cancelled", 2: "registered", 5: "registered"}
    assert counts == {PLACE: 1, crew: 3}


def test_the_last_cancellation_counts(restore):
    old = _row(PLACE, event=3, member=1, status="registered")
    acts_ = [(PLACE, 1, CANCEL, 1, AFTER), (PLACE, 1, CANCEL, STAFF, AFTER)]
    assert restore({PLACE: {1: old}}, {PLACE: {1: _cancelled(old)}}, acts_)[0][PLACE][1]["status"] == "registered"
    assert restore({PLACE: {1: old}}, {PLACE: {1: _cancelled(old)}}, acts_[::-1])[0][PLACE][1]["status"] == "cancelled"


def test_a_ticket_given_on_and_cancelled_by_its_new_holder_is_nobodys(restore):
    old = _row(PLACE, event=3, member=1, status="registered")
    offer = _row("events.EventTicketTransfer", registration=1, from_member=1, status="pending")
    back, _counts, _found = restore(
        {PLACE: {1: old}, "events.EventTicketTransfer": {7: offer}},
        {PLACE: {1: {**_cancelled(old), "member": 2}},
         "events.EventTicketTransfer": {7: {**offer, "status": "accepted", "accepted_by": 2, "decided_at": NOW}}},
        [(PLACE, 1, CANCEL, 2, AFTER)])
    assert back[PLACE][1]["status"] == "cancelled"
    assert back["events.EventTicketTransfer"][7]["status"] == "accepted"


def test_the_id_card_the_pass_and_the_team_application_end_with_the_place(restore):
    card, pass_, application = "events.EventIdCard", departures.PASS, departures.APPLICATION
    places = {pk: _row(PLACE, event=3, member=pk, status="registered") for pk in (1, 2, 5)}
    badge = _row(card, registration=1, status="active")
    pass_row = _row(pass_, holder=1, status="active", operation_id="event-3-reg-1-g2")
    applications = {pk: _row(application, member=pk, registration=pk, cohort=8, state="confirmed", version=1) for pk in (1, 2)}
    applications[5] = _row(application, member=5, registration=5, cohort=9, state="confirmed", version=1)
    cohorts = {pk: _row(departures.COHORT, team=6, state="confirmed", version=1) for pk in (8, 9)}
    people = {pk: _row(departures.TEAM_MEMBER, team=6, application=pk, member=pk, state="active") for pk in (1, 2)}
    back, counts, _found = restore(
        {PLACE: places, card: {1: badge}, pass_: {1: pass_row}, application: applications, departures.COHORT: cohorts,
         departures.TEAM: {6: _row(departures.TEAM, state="locked"), 7: _row(departures.TEAM)}, departures.TEAM_MEMBER: people},
        {PLACE: {pk: _cancelled(row) for pk, row in places.items()},
         card: {1: {**badge, "status": "revoked", "revoked_at": NOW, "revoked_reason": "Registration ended."}},
         pass_: {1: {**pass_row, "status": "revoked", "revoked_at": NOW}},
         application: {pk: {**row, "state": "withdrawn", "version": 2, "response_at": NOW} for pk, row in applications.items()},
         departures.COHORT: {pk: {**row, "state": "withdrawn", "version": 2} for pk, row in cohorts.items()}},
        # 1 cancelled for the whole team application, 5 was cancelled by staff.
        [(PLACE, 1, CANCEL, 1, AFTER), (PLACE, 2, CANCEL, 1, AFTER), (PLACE, 5, CANCEL, STAFF, AFTER)])
    assert {pk: row["status"] for pk, row in back[PLACE].items()} == {1: "cancelled", 2: "cancelled", 5: "registered"}
    assert (back[card][1]["status"], back[pass_][1]["status"]) == ("revoked", "revoked")
    assert {pk: row["state"] for pk, row in back[application].items()} == {1: "withdrawn", 2: "withdrawn", 5: "confirmed"}
    assert {pk: row["state"] for pk, row in back[departures.COHORT].items()} == {8: "withdrawn", 9: "confirmed"}
    assert [back[departures.TEAM][pk]["eligibility_issue"] for pk in (6, 7)] == [True, False]
    assert counts == {PLACE: 2}


@pytest.mark.parametrize("case, nobody", [
    ("stays", False), ("left", True), ("limited", True), ("other role", True), ("second role", False), ("no account", True)])
def test_the_preview_knows_when_no_manager_is_left(tmp_path, monkeypatch, case, nobody):
    asked = []
    monkeypatch.setattr(managers, "_somebody_active",
                        lambda _archive, people: asked.append(people) or case != "no account")
    member = _row(MEMBER, user=5, track="staff", status="active", assigned_role=2 if "role" in case else 1)
    rows = {MEMBER: {4: member, 6: _row(MEMBER, user=6, track="community", status="active")},
            managers.ROLE: {1: _row(managers.ROLE, granted_actions=["manage_makerspace"]),
                            2: _row(managers.ROLE, granted_actions=["manage_inventory"])},
            managers.MORE_ROLES: {1: {"membership": 4, "role": 1}} if case == "second role" else {},
            managers.LIMITS[0]: {1: {"membership": 4, "unit": 9}} if case == "limited" else {}}
    (tmp_path / "tenant").mkdir()
    (tmp_path / "manifest.json").write_text(json.dumps({"scope": "makerspace", "makerspace_id": 1}))
    for label, values in rows.items():
        (tmp_path / "tenant" / file_name(label)).write_text(
            json.dumps([{"pk": pk, "fields": fields} for pk, fields in values.items()]))
    changes = {MEMBER: {4: {"status": "revoked"}}} if case == "left" else {}
    assert managers.nobody_manages(SpaceArchive(tmp_path), changes) is nobody
    assert asked == ([{5}] if case in ("stays", "second role", "no account") else [])
