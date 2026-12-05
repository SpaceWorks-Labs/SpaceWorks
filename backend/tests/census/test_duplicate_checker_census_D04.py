"""Self-test of ``check_d04_duplicates``: keys registered through a local ``_case(...)`` table must be collected
(the r19 gap: the checker under-reported them), and a key registered twice must still be reported. No Django."""
import ast
import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("check_d04_duplicates", Path(__file__).with_name("check_d04_duplicates.py"))
checker = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(checker)

SOURCE = '''
_E = "events."
_INV = "events.invites"

def _case(module, name, maker):
    operation = key(module, name)
    return operation, maker

def _case2(name, exercise, module=_INV):
    return key(module, name), exercise

def _case3(module, name):
    return key(_E + module, name)

_P = "apps/events/mentoring/"
CONCAT = {_P + "round_workflow.py::visit.mutate": 9}

CASES = dict((
    _case(_INV, "redeem", 1),
    _case(_E + "promos", "create", 2),
    _case2("revoke", 3),
    _case2("add", 4, module="events.series"),
    _case3("short_links", "visits"),
))
'''


def _keys(source):
    return checker.Deriver(ast.parse(source)).derive()


def test_local_case_tables_are_collected():
    assert _keys(SOURCE) == {
        "apps/events/invites.py::redeem",
        "apps/events/promos.py::create",
        "apps/events/invites.py::revoke",
        "apps/events/series.py::add",
        "apps/events/short_links.py::visits",
        "apps/events/mentoring/round_workflow.py::visit.mutate",
    }


def test_unresolvable_arguments_are_skipped_not_guessed():
    assert _keys('def _case(m, n):\n    return key(m, n)\nCASES = dict((_case(x, "n"),))\n') == set()


def test_duplicate_across_files_is_reported(tmp_path):
    (tmp_path / "registry_census_D04.py").write_text("", encoding="utf-8")
    for name in ("a", "b"):
        (tmp_path / f"round11_{name}_census_D04.py").write_text(SOURCE, encoding="utf-8")
    found = checker.duplicates(tmp_path)
    assert set(found) == _keys(SOURCE)
    assert all(len(owners) == 2 for owners in found.values())


def test_concatenated_credit_reference_is_not_a_registered_key():
    source = '_P = "apps/shop/"\nROWS = (("apps.shop.tasks", "due", _P + "tasks.py::due"),)\n'
    assert _keys(source) == set()


def test_tuple_unpacked_module_constants_resolve_the_r15a_shape():
    source = ('_F, _B, _H = "forms_schema.profile_fields", "bookings.queue_filters", "hardware_requests.queue_filters"\n'
              'CASES = {key(_F, "normalize_dob"): 1, key(_B, "queue_window"): 2, key(_H, "RequestQueueFilter._due"): 3}\n')
    assert _keys(source) == {
        "apps/forms_schema/profile_fields.py::normalize_dob",
        "apps/bookings/queue_filters.py::queue_window",
        "apps/hardware_requests/queue_filters.py::RequestQueueFilter._due",
    }
    # a length mismatch is skipped, never guessed
    assert _keys('_A, _B = "x.y"\nCASES = {key(_B, "n"): 1}\n') == set()


def test_composite_calls_table_is_a_credit_reference():
    source = ('CASES = {"apps/a/tasks.py::run_task": composite("apps/a/tasks.py::run_task",'
              ' (("apps.a.sweeps", "sweep", "apps/a/sweeps.py::sweep"),), expect=None)}\n')
    assert _keys(source) == {"apps/a/tasks.py::run_task"}
