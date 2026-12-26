"""The data that a migration would refuse is named before the site is closed."""
import sqlite3
from pathlib import Path

import pytest

from apps.makerspaces.migration_support.upgrade_preflight import (
    NEWLY_RESERVED, held_address_warnings, role_rule_problems,
)
from apps.makerspaces.migration_support.duplicate_places import cancel_extra_places, duplicate_place_notice
from apps.makerspaces.migration_support.upgrade_preflight_records import duplicate_app_problems, old_archive_notice
from apps.makerspaces.public_profile_reserved import RESERVED_SEGMENTS

ROOT = Path(__file__).resolve().parents[2]


def places(rows, certificates=(), charged=(), paid=()):
    database = sqlite3.connect(":memory:")
    database.executescript(
        "CREATE TABLE events_event (id integer, title text);"
        "CREATE TABLE accounts_user (id integer, username text);"
        "CREATE TABLE events_eventregistration (id integer, event_id integer, member_id integer, status text,"
        " cancelled_at text);"
        "CREATE TABLE events_eventattendancecertificate (registration_id integer);"
        "CREATE TABLE payments_payment (id integer PRIMARY KEY, subject_type text, subject_id integer, status text,"
        " updated_at text);"
        "INSERT INTO events_event VALUES (5, 'Soldering night');"
        "INSERT INTO accounts_user VALUES (1, 'asha'), (2, 'ben');")
    database.executemany("INSERT INTO events_eventregistration VALUES (?, ?, ?, ?, NULL)", rows)
    database.executemany("INSERT INTO events_eventattendancecertificate VALUES (?)", [(pk,) for pk in certificates])
    charges = [(100 + pk, pk, "pending") for pk in charged] + [(100 + pk, pk, "paid_offline") for pk in paid]
    database.executemany("INSERT INTO payments_payment VALUES (?, 'event_registration', ?, ?, NULL)", charges)
    return database


class _Cursor:
    """sqlite takes ``?`` where the database drivers of Django take ``%s``."""

    def __init__(self, database):
        self.cursor = database.cursor()

    def execute(self, sql, params=()):
        self.cursor.execute(sql.replace("%s", "?"), params)

    def __getattr__(self, name):
        return getattr(self.cursor, name)


def charge_statuses(database):
    return dict(database.execute("SELECT subject_id, status FROM payments_payment"))


def statuses(database):
    return dict(database.execute("SELECT id, status FROM events_eventregistration"))


def test_the_attended_place_is_kept_and_the_operator_is_told():
    database = places([(9, 5, 1, "registered"), (12, 5, 1, "attended"), (13, 5, 2, "registered")], charged=[9])
    lines = duplicate_place_notice(database.cursor(), True)
    assert lines[0].startswith("Note (the update goes on)") and "nothing is deleted" in lines[0]
    assert lines[1:] == ["  event 5 (Soldering night): asha, keeps registration 12 (attended)",
                         "  event 5 (Soldering night): asha, cancels registration 9 (registered); "
                         "its unpaid charge is cancelled"]
    assert cancel_extra_places(_Cursor(database), True) == 1
    assert statuses(database) == {9: "cancelled", 12: "attended", 13: "registered"}


@pytest.mark.parametrize("rows, certificates, charged, kept", [
    ([(1, 5, 1, "attended"), (2, 5, 1, "attended")], (), (), 1),
    ([(1, 5, 1, "attended"), (2, 5, 1, "attended")], (2,), (), 2),
    ([(1, 5, 1, "attended"), (2, 5, 1, "attended")], (), (2,), 2),
    ([(1, 5, 1, "waitlisted"), (2, 5, 1, "registered"), (3, 5, 1, "pending_approval")], (), (), 2),
])
def test_one_place_stays_for_each_person_and_event(rows, certificates, charged, kept):
    database = places(rows, certificates, charged)
    cancel_extra_places(_Cursor(database), True)
    assert [pk for pk, status in statuses(database).items() if status != "cancelled"] == [kept]


def test_cancelled_places_and_places_without_an_account_are_left_alone():
    database = places([(9, 5, 1, "cancelled"), (12, 5, 1, "registered"),
                       (13, 5, None, "registered"), (14, 5, None, "registered")])
    assert duplicate_place_notice(database.cursor(), False) == []
    assert cancel_extra_places(_Cursor(database), False) == 0


@pytest.mark.parametrize("status", ["attended", "registered"])
def test_a_paid_place_never_loses_to_an_unpaid_one(status):
    database = places([(1, 5, 1, "attended"), (2, 5, 1, status)], certificates=[1], charged=[1], paid=[2])
    cancel_extra_places(_Cursor(database), True)
    assert statuses(database) == {1: "cancelled", 2: status}
    assert charge_statuses(database) == {1: "canceled", 2: "paid_offline"}


def test_a_second_paid_place_stays_paid_and_is_marked_cancelled_for_the_refund_sweep(caplog):
    database = places([(1, 5, 1, "attended"), (2, 5, 1, "registered")], paid=[1, 2])
    assert "a refund is offered for staff to decide" in duplicate_place_notice(database.cursor(), True)[2]
    cancel_extra_places(_Cursor(database), True)
    assert charge_statuses(database) == {1: "paid_offline", 2: "paid_offline"}
    stamps = dict(database.execute("SELECT id, cancelled_at FROM events_eventregistration"))
    assert stamps[1] is None and stamps[2]
    assert "registration 2; charges: 102 (paid_offline)" in caplog.text and "asha" not in caplog.text


def test_each_cancelled_charge_is_logged_with_its_registration(caplog):
    database = places([(1, 5, 1, "attended"), (2, 5, 1, "registered")], charged=[2])
    cancel_extra_places(_Cursor(database), True)
    assert "registration 2; charges: 102 (was pending, now canceled)" in caplog.text


def test_refund_cases_exist_before_the_places_are_cancelled():
    """The sweep ignores cancellations older than the refund cases (their migration's apply time)."""
    from django.db.migrations.loader import MigrationLoader

    graph = MigrationLoader(None).graph
    graph.ensure_not_cyclic()
    plan = graph.forwards_plan(("events", "0043_events_programme_backfills"))
    assert ("payments", "0023_refund_cases") in plan


def records(rows_sql, table, columns):
    db = sqlite3.connect(":memory:")
    db.execute(f"CREATE TABLE {table} ({columns})")
    db.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * (columns.count(',') + 1))})", rows_sql)
    return db.cursor()


def test_two_approved_apps_for_the_server_are_named():
    columns = "id INTEGER, app_id TEXT, platform TEXT, environment TEXT, status TEXT, makerspace_id INTEGER"
    rows = [(1, "one.app", "android", "production", "approved", None),
            (2, "two.app", "android", "production", "approved", None),
            (3, "own.app", "android", "production", "approved", 4),
            (4, "old.app", "ios", "production", "revoked", None), (5, "new.app", "ios", "production", "approved", None)]
    lines = duplicate_app_problems(records(rows, "accounts_nativeappregistration", columns))
    assert "revoke" in lines[0] and [line.split("app ")[1] for line in lines[1:]] == ["one.app", "two.app"]
    assert duplicate_app_problems(records(rows[2:], "accounts_nativeappregistration", columns)) == []


def test_old_parts_of_backup_archives_are_noted_with_what_happens_to_the_files():
    table = "backup_backupartifactcomponent"
    lines = old_archive_notice(records([(1, "main"), (2, "slice")], table, "id INTEGER, kind TEXT"))
    assert "1 record(s)" in lines[0] and "no backup file is changed" in lines[0] and "expires" in lines[0]
    assert old_archive_notice(records([(1, "main")], table, "id INTEGER, kind TEXT")) == []


def snapshot(kind):
    role = {"id": 7, "makerspace_id": 1, "name": "Laser helpers", "slug": "laser-helpers", "legacy_role": "",
            "granted_actions": [], "is_default": False, "is_protected": False}
    rows = {label: [] for label in (
        "makerspaces.MembershipRequest", "makerspaces.MakerspaceMembership", "makerspaces.MembershipAdditionalRole",
        "operations.ReportSchedule", "accounts.StaffInvitation", "machines.MembershipMachineTypeScope",
        "machines.MachineType", "machines.Machine")}
    rows["makerspaces.Makerspace"] = [{"id": 1, "name": "North Lab", "slug": "north"}]
    rows["makerspaces.MakerspaceRole"] = [role]
    rows["integrations.NotificationRecipient"] = [
        {"id": 3, "makerspace_id": 1, "feature": "hardware", "event": "requested", "kind": kind, "role_id": 7}]
    return rows


def test_a_rule_for_a_custom_role_is_named_with_the_remedy():
    from apps.makerspaces.migration_support.fixed_roles_snapshot import PRE_SCHEMA_FIELDS

    data = {**{label: [] for label in PRE_SCHEMA_FIELDS}, "role_type_links": [], "role_machine_links": [], **snapshot("role")}
    lines = role_rule_problems(data)
    assert "named people" in lines[0]
    assert lines[1:] == ["  rule 3, space North Lab: hardware / requested to the role Laser helpers"]


def test_the_updater_asks_before_it_stops_the_app():
    update = (ROOT / "scripts/update.sh").read_text(encoding="utf-8")
    assert update.index("check_data_before_update") < update.index('stop "$APP_SERVICE"')
    asked = (ROOT / "scripts/update-rollback.sh").read_text(encoding="utf-8")
    assert "run --rm --no-deps -T migrate --role migrate python manage.py preflight_upgrade" in asked


def test_a_held_address_that_became_a_page_is_named_as_a_warning():
    lines = held_address_warnings(_Rows([("confirm-contact", "Fab Lab", None, None),
                                         ("donate", None, None, "sam")]))
    assert lines[0].startswith("Warning (the update goes on)")
    assert lines[1:] == ["  /confirm-contact: space Fab Lab", "  /donate: person sam"]
    assert held_address_warnings(_Rows([])) == []


def test_every_newly_reserved_address_is_reserved():
    assert set(NEWLY_RESERVED) <= RESERVED_SEGMENTS


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, _sql):
        pass

    def fetchall(self):
        return self.rows
