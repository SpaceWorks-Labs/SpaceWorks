"""No queryset in ``apps`` asks PostgreSQL for a row lock it refuses (see ``tests/lock_join_scan.py``)."""

import ast
import importlib

import pytest
from django.db import DEFAULT_DB_ALIAS, connections
from django.db.models import Q

from tests.lock_join_scan import ROOT, Report, scan

# Keeps the scan from going blind: it compiled 2026 locked querysets when this guard was written.
REACHED_AT_LEAST = 1900
# Locked querysets whose filter names the scan cannot work out, so it has not checked their joins. Each was read by
# hand: plain equality or ``__in`` on the row's own columns, or a lock on the row alone. Add one only after reading it.
UNREADABLE = [
    ("apps/core/lock_order.py", "**{f'{tenant_field}__in': ids}"),
    ("apps/events/answer_derivations/workflow.py", "**subject_filter(subject)"),
    ("apps/events/answer_derivations/workflow.py", "**subject_filter(subject)"),
    ("apps/events/contributions/grant_sources.py", "**where"),
    ("apps/events/machine_use_services.py", "**kwargs"),
    ("apps/events/programme/form_lifecycle.py", "**subject_filter(subject)"),
    ("apps/hardware_requests/replay_prepare.py", "**owner"),
    ("apps/hardware_requests/replay_prepare.py", "**owner"),
    ("apps/hardware_requests/replay_recovery_policy.py", "reduce(or_, predicates)"),
    ("apps/hosting_requests/workflow.py", "**lookup"),
    ("apps/machines/service_workflow_start.py", "candidate_scope"),
    ("apps/machines/service_workflow_start.py", "candidate_scope"),
    ("apps/machines/service_workflow_start.py", "candidate_scope"),
    ("apps/makerspaces/minors.py", "**signed"),
    ("apps/operations/views_report_views.py", "rows"),
    ("apps/payments/pricing/admin_services.py", "**{field: target}"),
    ("apps/payments_rail/dispute_ingest.py", "**lookup"),
]


@pytest.fixture(autouse=True)
def compile_without_a_database(monkeypatch):
    default = connections[DEFAULT_DB_ALIAS]
    monkeypatch.setattr(default, "get_autocommit", lambda: False)
    monkeypatch.setitem(vars(default), "pg_version", 160000)


def test_every_row_lock_compiles_to_sql_postgresql_accepts():
    report = Report()
    for source in sorted((ROOT / "apps").rglob("*.py")):
        text = source.read_text(encoding="utf-8-sig")
        if "migrations" in source.parts or "select_for_update" not in text:
            continue
        path = source.relative_to(ROOT).as_posix()
        module = importlib.import_module(path.removesuffix(".py").removesuffix("/__init__").replace("/", "."))
        scan(ast.parse(text), vars(module), path, report)
    assert report.faults == {}, "Lock the row alone: select_for_update(of=(\"self\",)), or drop the join."
    held, found = sorted(UNREADABLE), sorted((path, text) for path, _, text in report.unread)
    places = "".join(f"\n  {path}:{line} {text}" for path, line, text in sorted(report.unread))
    assert found == held, f"not readable: {len(found)}. Read each new place, then list it in UNREADABLE.{places}"
    assert len(report.reached) >= REACHED_AT_LEAST, f"{len(report.reached)}: the scan no longer reaches the row locks it used to check."


SAMPLES = {
    # The erasure withdrawal that failed for every member.
    "nullable select_related": 'X.objects.select_for_update().select_related("membership").get(pk=pk)',
    "lock added by a helper": 'locked(X.objects.select_related("membership")).first()',
    "nullable relation in of": 'X.objects.select_for_update(of=("self", "membership")).select_related("membership").first()',
    "of is lost with values_list": 'X.objects.select_for_update(of=("self",)).values_list("membership__user_id").first()',
    "filter through a nullable relation": 'X.objects.select_for_update().filter(membership__user__isnull=True).first()',
    "the first branch of a conditional Q":
        'X.objects.select_for_update().filter(Q(membership__user__isnull=True) if pk else Q(pk=pk)).first()',
    "distinct": 'X.objects.select_for_update(of=("self",)).distinct().first()',
    # The expiry sweep of report exports (F36): the join came from a helper's Q built by ``**``.
    "exclude through a helper's spread lookup": 'X.objects.exclude(unclaimed()).select_for_update().first()',
}


@pytest.mark.parametrize("line", SAMPLES.values(), ids=SAMPLES)
def test_the_scan_sees_each_refused_shape(line):
    assert _faults(line)


@pytest.mark.parametrize("line", [
    'X.objects.select_for_update(of=("self",)).select_related("membership").get(pk=pk)',
    'X.objects.select_for_update().select_related("makerspace").get(pk=pk)',
])
def test_the_scan_accepts_a_lock_on_the_row_alone(line):
    assert not _faults(line)


@pytest.mark.parametrize("line", [
    'X.objects.select_for_update().filter(**owner(pk)).first()',
    'X.objects.select_for_update().filter(condition(pk)).first()',
    'X.objects.select_for_update().filter(Q(**owner(pk)) | Q(pk=pk)).first()',
    'X.objects.filter(**{"pk": pk, **owner(pk)}).select_for_update().first()',
    'X.objects.select_for_update().filter(status="a").filter(**pk).first()',
    'X.objects.select_for_update().filter(~Q(**owner(pk))).first()',
    'X.objects.select_for_update().filter(Q(**owner(pk)) if pk else Q(pk=pk)).first()',
])
def test_a_queryset_with_unreadable_filter_names_does_not_count_as_checked(line):
    report = _report(line)
    assert report.unread and not report.reached


def test_lookups_added_to_a_dict_are_read():
    tree = ast.parse("def sample(pk):\n    found = {}\n    found['membership__user__isnull'] = True\n"
                     "    return X.objects.select_for_update().filter(**found).first()")
    from apps.makerspaces.models import MembershipErasureRequest

    report = Report()
    scan(tree, {"X": MembershipErasureRequest}, "sample.py", report)
    assert report.faults and not report.unread


def locked(rows):
    return rows.select_for_update()


def unclaimed():
    gate = "membership__"
    return Q(**{gate + "user__username__in": ("a", "b")})


def _faults(line):
    return _report(line).faults


def _report(line):
    from apps.makerspaces.models import MembershipErasureRequest

    report = Report()
    tree = ast.parse(f"def sample(pk):\n    return {line}")
    scan(tree, {"X": MembershipErasureRequest, "Q": Q, "locked": locked, "unclaimed": unclaimed}, "sample.py", report)
    return report
