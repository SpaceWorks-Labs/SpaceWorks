"""Scanner regressions and a first-of-month transition missed by ordinary months."""
import ast
from hashlib import sha256
import pytest

from tests.census.inventory_census_D04 import Inventory, fingerprint
from tests.census.scenarios_census_D04 import instant, SCENARIOS


def test_source_fingerprint_has_a_python_version_independent_wire_format():
    node = ast.parse("def f(): pass").body[0]
    expected = b'{"_type":"FunctionDef","args":{"_type":"arguments"},"body":[{"_type":"Pass"}],"name":"f"}'
    assert fingerprint(node) == sha256(expected).hexdigest()
    node.lineno = 100
    assert fingerprint(node) == sha256(expected).hexdigest()


def test_import_rebinding_cannot_inherit_a_local_day_exception():
    values = []
    for module in ("apps.makerspaces.local_time", "apps.example"):
        source = f"from {module} import to_local\ndef day(space, now):\n    return to_local(space, now).date()"
        visitor = Inventory("apps/example/time_policy.py", ast.parse(source))
        visitor.visit(visitor.tree)
        values.append(visitor.operations[0].fingerprint)
    assert values[0] != values[1]


@pytest.mark.parametrize("source,kind", [
    ("from datetime import datetime as Clock\nClock.now()", "naive-clock"),
    ("import datetime as dt\ndt.datetime.utcnow()", "naive-clock"),
    ("from datetime import date as Day\nDay.today()", "naive-clock"),
    ("from datetime import datetime as Clock\nClock.now(tz=None)", "naive-clock"),
    ("from datetime import datetime, UTC\ndatetime.now(UTC)", "aware-clock"),
    ("from datetime import datetime, UTC\ndatetime.now(tz=UTC)", "aware-clock"),
    ("from django.utils import timezone as clock\nclock.localdate()", "calendar-bypass"),
    ("from zoneinfo import ZoneInfo as Zone\nZone('America/New_York')", "zone-construction"),
])
def test_source_scanner_recognizes_import_aliases_and_explicit_naive_clocks(source, kind):
    visitor = Inventory("apps/example/time_policy.py", ast.parse(source))
    visitor.visit(visitor.tree)
    assert [(site.kind, site.line) for site in visitor.sites] == [(kind, 2)]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda case: case.name)
def test_naive_instants_are_refused_at_local_day_boundary(scenario):
    from apps.makerspaces.local_time import to_local, is_open, next_open_interval
    naive = scenario.now.replace(tzinfo=None)
    for function in (to_local, is_open, next_open_interval):
        with pytest.raises(ValueError) as caught:
            function(scenario.space(), naive)
        assert str(caught.value) == "An aware datetime is required."


def test_monthly_membership_summary_remains_at_eight_when_dst_ends_on_the_first(monkeypatch):
    from apps.makerspaces import membership_summary as module
    space = SCENARIOS[0].space()
    monkeypatch.setattr(module.timezone, "now", lambda: instant("2026-11-01T03:30Z"))
    assert module._first_of_next_month(space) == instant("2026-11-01T13:00Z")
