"""The restore's insert setting and pointer order, without a database (decision 2202)."""
import re
from importlib import import_module
from pathlib import Path

from django.apps import apps
from django.conf import settings

from apps.backup import space_restore_guards as guards
from tests.backup.migration_guards import before_insert_guards, tables_read
from tests.backup.restore_insert_guards import HONOURS_RESTORE, POINTER_SET_AFTERWARDS, READS_A_LATER_TABLE, decided

SQL = import_module("apps.backup.migrations._space_restore_insert_guards")


def _functions(sql):
    return dict(re.findall(r"CREATE OR REPLACE FUNCTION (\w+)\(\)(.*?)END; \$\$;", sql, re.S))


def test_exactly_the_listed_guards_honour_the_setting_and_the_reverse_forgets_it():
    forward, reverse = _functions(SQL.FORWARD), _functions(SQL.REVERSE)
    assert set(forward) == set(reverse) == HONOURS_RESTORE
    assert all(guards.SETTING in body for body in forward.values())
    assert guards.SETTING not in SQL.REVERSE and "__" not in SQL.FORWARD + SQL.REVERSE
    # The setting is compared with the row's own makerspace, never just "is it on".
    assert all(re.search(r"makerspace_id(_snapshot)?::text", body) for body in forward.values())


def test_every_refusal_the_guards_had_is_still_there():
    refusals = re.compile(r"RAISE EXCEPTION '([^']+)'")
    assert refusals.findall(SQL.FORWARD) == refusals.findall(SQL.REVERSE)


def test_only_the_space_restore_sets_the_setting():
    root = Path(settings.BASE_DIR) / "apps"
    named = {path.relative_to(root).as_posix() for path in root.rglob("*.py")
             if guards.SETTING in path.read_text(encoding="utf-8")}
    assert named == {"backup/space_restore_guards.py", "backup/migrations/_space_restore_insert_guards.py",
                     "backup/migrations/0040_space_restore_insert_guards.py"}
    entered = {path.relative_to(root).as_posix() for path in root.rglob("*.py")
               if "restoring_space(" in path.read_text(encoding="utf-8")}
    assert entered == {"backup/space_restore_guards.py", "backup/space_restore_apply.py"}


def test_deferred_pointers_are_real_nullable_keys():
    for label, names in guards.DEFERRED_POINTERS.items():
        for name in names:
            field = apps.get_model(label)._meta.get_field(name)
            assert field.is_relation and field.null, (label, name)


def test_a_pointer_is_taken_out_of_the_row_and_remembered():
    model = apps.get_model("events.HackathonSubmission")
    deferral = guards.PointerDeferral()
    row = {"pk": 7, "fields": {"title": "Rover", "current_snapshot": 9}}
    assert deferral.strip(model, row) == {"pk": 7, "fields": {"title": "Rover", "current_snapshot": None}}
    assert row["fields"]["current_snapshot"] == 9  # the archive's cached row is not edited
    assert deferral.pending == [(model, 7, {"current_snapshot": 9})]
    unset = {"pk": 8, "fields": {"title": "Kite", "current_snapshot": None}}
    assert deferral.strip(model, unset) is unset and len(deferral.pending) == 1


def test_rows_pointing_at_their_own_table_go_in_parents_first():
    model = apps.get_model("events.SubmissionSnapshot")
    rows = [{"pk": pk, "fields": {"amendment_of": parent}} for pk, parent in ((3, 2), (1, None), (2, 1), (5, 99))]
    order = [row["pk"] for row in guards.parents_first(model, rows)]
    assert sorted(order) == [1, 2, 3, 5]
    assert order.index(1) < order.index(2) < order.index(3)


def test_a_long_or_circular_chain_still_yields_every_row_once():
    model = apps.get_model("payments.Refund")
    chain = [{"pk": pk, "fields": {"amends": pk - 1 or None}} for pk in range(3000, 0, -1)]
    assert [row["pk"] for row in guards.parents_first(model, chain)] == list(range(1, 3001))
    loop = [{"pk": 1, "fields": {"amends": 2}}, {"pk": 2, "fields": {"amends": 1}}]
    assert {row["pk"] for row in guards.parents_first(model, loop)} == {1, 2}


def _models_in_insert_order():
    from apps.backup.space_restore_plan import KEPT_LIVE, restorable_labels
    from apps.tenant_migration.dependency_order import topologically_sort_models
    by_key = topologically_sort_models([apps.get_model(label) for label in (*restorable_labels(), *KEPT_LIVE)])
    ordered = guards.insert_order(by_key)
    assert sorted(m._meta.label for m in ordered) == sorted(m._meta.label for m in by_key)
    return ordered


def test_rows_go_in_after_the_tables_their_guard_reads_without_a_foreign_key():
    position = {model._meta.label: index for index, model in enumerate(_models_in_insert_order())}
    assert position["events.EventAttendanceCorrection"] > position["events.EventCheckInEvent"]
    for label, first in guards.INSERT_AFTER.items():
        assert all(position[label] > position[other] for other in first), label


def test_a_table_moved_back_is_still_ahead_of_every_table_that_points_at_it():
    ordered = _models_in_insert_order()
    position = {model: index for index, model in enumerate(ordered)}
    for model in ordered:
        for field in model._meta.concrete_fields:
            target = field.related_model if field.is_relation else None
            if target in position and target is not model and target._meta.label in guards.INSERT_AFTER:
                assert position[target] < position[model], (model._meta.label, field.name)


def test_walk_every_insert_guard_in_the_migrations_is_decided():
    tables = {model._meta.db_table for model in _models_in_insert_order()}
    functions = {function for table, function in before_insert_guards() if table in tables}
    # The replay itself must see the guards, also those a Python step installs.
    assert len(functions) > 150 and HONOURS_RESTORE | POINTER_SET_AFTERWARDS <= functions
    undecided = sorted(function for function in functions if not decided(function))
    assert not undecided, f"decide in restore_insert_guards.py how a restore passes: {undecided}"


def test_walk_no_insert_guard_in_the_migrations_reads_a_table_restored_later():
    position = {model._meta.db_table: index for index, model in enumerate(_models_in_insert_order())}
    early = {(table, function, read) for (table, function), body in before_insert_guards().items()
             if table in position and function not in READS_A_LATER_TABLE
             for read in tables_read(body) if position.get(read, -1) > position[table]}
    assert not early, f"order these in space_restore_guards.INSERT_AFTER, or review the guard: {sorted(early)}"
