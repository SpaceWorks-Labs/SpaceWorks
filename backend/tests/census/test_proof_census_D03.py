"""Adversarial examples protect the census itself against false certificates."""
import ast
from textwrap import dedent

import pytest

from tests.census.proof_census_D03 import certificate
from tests.census.source_census_D03 import Writes

LOCKED = "row = Thing.objects.select_for_update().get(pk=pk)"
SAVE = "row.save(update_fields=['count'])"


def sites(source):
    visitor = Writes("apps/example/service.py", ast.parse(dedent(source)), {"count", "state"})
    visitor.visit(visitor.tree)
    return visitor.sites


@pytest.mark.parametrize("body, expected", [
    (f"@transaction.atomic\ndef command():\n    {LOCKED}\n    {SAVE}", "lexical_atomic_same_row"),
    (f"def command():\n    {LOCKED}\n    {SAVE}", None),
    (f"@transaction.atomic\ndef command():\n    other = Thing.objects.select_for_update().get(pk=pk)\n    {SAVE}", None),
    (f"@transaction.atomic\ndef command():\n    if flag:\n        {LOCKED}\n    {SAVE}", None),
    (f"def command():\n    with transaction.atomic():\n        {LOCKED}\n    {SAVE}", None),
    (f"@transaction.atomic\ndef command():\n    row = Thing.objects.select_for_update().filter(pk=pk)\n    {SAVE}", None),
    (f"@transaction.atomic\ndef command():\n    {LOCKED}\n    row = stale\n    {SAVE}", None),
    (f"@transaction.atomic\ndef command():\n    row = Thing.objects.select_for_update(of=('parent',)).get(pk=pk)\n    {SAVE}", None),
    (f"@transaction.atomic\ndef command():\n    row = Thing.objects.get(pk=Other.objects.select_for_update().get(pk=pk).pk)\n    {SAVE}", None),
    (f"@transaction.atomic\ndef command():\n    {LOCKED}\n    transaction.commit()\n    {SAVE}", None),
    (f"def command():\n    with transaction.atomic(using='replica'):\n        {LOCKED}\n        {SAVE}", None),
    (f"@transaction.atomic\ndef command():\n    row = Thing.objects.using('replica').select_for_update().get(pk=pk)\n    {SAVE}", None),
    (f"@transaction.atomic\ndef command():\n    {LOCKED}; row = stale; {SAVE}", None),
    (f"@transaction.atomic\ndef command():\n    {LOCKED}\n    row.pk = other_pk\n    {SAVE}", None),
    ("def command():\n    Thing.objects.filter(pk=pk).update(count=F('count') + 1)", "same_column_F_expression"),
    ("def command():\n    Thing.objects.filter(pk=pk).update(count=F('other') + 1)", None),
    ("def command():\n    Thing.objects.filter(pk=pk).update(count=F('count') + stale)", None),
    ("def command():\n    Thing.objects.filter(pk=pk).update(count=F('count') if flag else stale)", None),
    ("def command():\n    Thing.objects.filter(state='open').update(state='closed')", "same_column_conditional_update"),
    ("def command():\n    Thing.objects.filter(pk=pk).update(state='closed')", None),
    ("def command():\n    Thing.objects.filter(pk=Other.objects.filter(state='open')).update(state='closed')", None),
])
def test_certificate_refuses_unrelated_lazy_released_or_branch_only_locks(body, expected):
    (site,) = sites(body)
    assert certificate(site) == expected


@pytest.mark.parametrize("statement, expected", [
    ("row.save(update_fields=['count'])", ["save"]),
    ("row.asave(update_fields=fields)", ["asave"]),
    ("rows.update(**values)", ["update"]),
    ("rows.bulk_update(objects, ['count'])", ["bulk_update"]),
    ("rows.abulk_update(objects, fields)", ["abulk_update"]),
    ("rows.create(event=event)", ["create"]),
    ("rows.bulk_create(objects)", ["bulk_create"]),
    ("rows.get_or_create(pk=pk)", ["get_or_create"]),
    ("rows.update_or_create(pk=pk, defaults=values)", ["update_or_create"]),
    ("cursor.execute(sql, args)", ["execute"]),
    ("cursor.executemany('UPDATE things SET count=%s', rows)", ["executemany"]),
    ("cursor.execute('SELECT id FROM things FOR UPDATE')", []),
    ("cursor.execute('UPDATE things SET count=1;')", ["execute"]),
    ("row.save(update_fields=['description'])", []),
])
def test_enumerator_keeps_dynamic_async_bulk_raw_and_admission_writers(statement, expected):
    assert [site.kind for site in sites(f"def command():\n    {statement}")] == expected
