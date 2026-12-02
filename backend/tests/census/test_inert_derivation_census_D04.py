"""The inert-operation premises must reject any use that interprets the clock (round 8)."""
import ast

import pytest

from tests.census.adapters.d04_recordonly import clock_stamp_only, name_only


def function(source):
    return ast.parse(source).body[0]


@pytest.mark.parametrize("body", [
    "row.at = timezone.now()",
    "now = timezone.now()\n    row.a, row.b = (now, now)",
    "a, row.at = (1, timezone.now())\n    return a",
    "Model.objects.create(created_at=timezone.now())",
    "return {'at': timezone.now()}",
])
def test_stamp_only_uses_are_inert(body):
    assert clock_stamp_only(function(f"def f(row):\n    {body}\n"))


@pytest.mark.parametrize("body", [
    "return timezone.now() > row.expires_at",
    "now = timezone.now()\n    return now + WINDOW",
    "now = timezone.now()\n    return Model.objects.filter(expires_at__gt=now)",
    "return helper(timezone.now())",
    "now = timezone.now()\n    now = now.replace(day=1)\n    row.at = now",
    "row.at = timezone.now().date()",
    "return other(now=timezone.now())",
])
def test_interpreted_clock_is_not_inert(body):
    assert not clock_stamp_only(function(f"def f(row):\n    {body}\n"))


def test_name_only_rejects_date_work():
    assert name_only(function("def schedule(x):\n    x.save()\n"))
    assert not name_only(function("def schedule(x):\n    return x.due_at < y\n"))
    assert not name_only(function("def schedule(x):\n    return x.starts_at.date()\n"))
    assert not name_only(function("def schedule(x):\n    return timedelta(days=1)\n"))
