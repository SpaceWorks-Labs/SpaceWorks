"""Forwarding proofs preserve the same-row and live-transaction requirements."""
import ast
from textwrap import dedent

import pytest

from tests.census.adapters.d03_locks import LockSources, locked_result
from tests.census.proof_census_D03 import certificate, locked_assignment
from tests.census.source_census_D03 import Writes

PATH = "apps/example/service.py"
LOCK = "Thing.objects.select_for_update().get(pk=pk)"


def sites(source):
    tree = ast.parse(dedent(source))
    visitor = Writes(PATH, tree, {"count", "state"})
    visitor.visit(tree)
    return visitor.sites


def command(helper, expression="load(pk)", prefix="", atomic="@transaction.atomic"):
    return f"{prefix}\n{helper}\n{atomic}\ndef command():\n    row = {expression}\n    row.save(update_fields=['count'])"


@pytest.mark.parametrize("helper, expression", [
    (f"def load(pk):\n    return {LOCK}", "load(pk)"),
    (f"def load(pk):\n    row = {LOCK}\n    if row is None:\n        raise NotFound()\n    return row", "load(pk)"),
    (f"def load(pk):\n    return {LOCK}\ndef outer(pk):\n    return load(pk)", "outer(pk)"),
    ("def narrow(queryset):\n    if all_rows:\n        return queryset\n    if empty:\n        return queryset.none()\n    return queryset.filter(state='open')",
     "narrow(Thing.objects.select_for_update()).get(pk=pk)"),
])
def test_helper_returns_the_evaluated_locked_receiver(helper, expression):
    (site,) = sites(command(helper, expression))
    assert certificate(site) == "lexical_atomic_forwarded_row"


@pytest.mark.parametrize("helper, expression, prefix, atomic", [
    (f"def load(pk):\n    return {LOCK}", "load(pk)", "", ""),
    ("def load(pk):\n    return Thing.objects.get(pk=pk)", "load(pk)", "", "@transaction.atomic"),
    (f"def load(pk):\n    other = {LOCK}\n    return stale", "load(pk)", "", "@transaction.atomic"),
    (f"def load(pk):\n    if flag:\n        return {LOCK}\n    return stale", "load(pk)", "", "@transaction.atomic"),
    (f"def load(pk):\n    if flag:\n        row = {LOCK}\n    return row", "load(pk)", "", "@transaction.atomic"),
    (f"def load(pk):\n    row = {LOCK}\n    row = stale\n    return row", "load(pk)", "", "@transaction.atomic"),
    (f"def load(pk):\n    with transaction.atomic():\n        return {LOCK}", "load(pk)", "", "@transaction.atomic"),
    (f"@unknown\ndef load(pk):\n    return {LOCK}", "load(pk)", "", "@transaction.atomic"),
    ("def load(pk):\n    return Thing.objects.select_for_update().filter(pk=pk)", "load(pk)", "", "@transaction.atomic"),
    (f"def load(pk):\n    row = {LOCK}\n    row.pk = other_pk\n    return row", "load(pk)", "", "@transaction.atomic"),
    (f"def load(pk):\n    row = {LOCK}\n    transaction.rollback()\n    return row", "load(pk)", "", "@transaction.atomic"),
    ("def load(pk):\n    return load(pk)", "load(pk)", "", "@transaction.atomic"),
    ("def load():\n    return Thing.objects.using('replica')", "load().select_for_update().get(pk=pk)", "", "@transaction.atomic"),
    ("", "Thing.objects.using('replica').select_for_update().get(pk=pk)", "", "@transaction.atomic"),
    ("", "Thing.objects.select_for_update().using('replica').get(pk=pk)", "", "@transaction.atomic"),
    ("", "Thing.objects.values('count').select_for_update().get(pk=pk)", "", "@transaction.atomic"),
    ("", "Thing.objects.select_for_update(of=('parent',)).get(pk=pk)", "", "@transaction.atomic"),
    ("", "get_object_or_404(Thing.objects, pk=Other.objects.select_for_update().get(pk=pk).pk)",
     "from django.shortcuts import get_object_or_404", "@transaction.atomic"),
])
def test_forwarding_refuses_unproved_or_released_locks(helper, expression, prefix, atomic):
    (site,) = sites(command(helper, expression, prefix, atomic))
    assert certificate(site) is None


def test_django_shortcut_is_resolved_by_import_and_not_by_spelling():
    expression = "lookup(Thing.objects.select_for_update(), pk=pk)"
    (site,) = sites(command("", expression, "from django.shortcuts import get_object_or_404 as lookup"))
    assert certificate(site) == "lexical_atomic_forwarded_row"
    (site,) = sites(command("def lookup(*args, **kwargs):\n    return stale", expression))
    assert certificate(site) is None
    (site,) = sites(command("def lookup(*args, **kwargs):\n    return stale", expression,
                           "from django.shortcuts import get_object_or_404 as lookup"))
    assert certificate(site) is None


def test_relative_import_and_query_forwarder_are_read_from_the_actual_source():
    source = command("", "load(actor, pk)", "from .locks import load")
    (site,) = sites(source)
    trees = {
        "apps/example/locks.py": ast.parse(dedent('''
            from .scope import narrow
            def load(actor, pk):
                return narrow(actor, Thing.objects.select_for_update()).get(pk=pk)
        ''')),
        "apps/example/scope.py": ast.parse(dedent('''
            def narrow(actor, queryset):
                if actor.all_rows:
                    return queryset
                return queryset.filter(owner=actor)
        ''')),
    }
    sources = LockSources({PATH: ast.parse(source), **trees})
    assert locked_assignment(site, lambda expr: locked_result(site, expr, sources)) is True
    trees["apps/example/scope.py"] = ast.parse("def narrow(actor, queryset):\n    return Thing.objects.all()")
    sources = LockSources({PATH: ast.parse(source), **trees})
    assert locked_assignment(site, lambda expr: locked_result(site, expr, sources)) is False


@pytest.mark.parametrize("name", ["post", "delete"])
def test_bodyless_and_non_drf_writers_still_require_concurrency_proofs(name):
    # Decision 581 makes input boundaries N/A, never the mutation dimension.
    source = f"def {name}(request):\n    row.save(update_fields=['state'])"
    (site,) = sites(source)
    assert site.function == name
    assert site.fields == ("state",)
    assert certificate(site) is None


def test_plain_django_handler_with_same_row_lock_is_classified_without_a_serializer():
    (site,) = sites(f"@transaction.atomic\ndef handler(request):\n    row = {LOCK}\n    row.save(update_fields=['state'])")
    assert site.function == "handler"
    assert certificate(site) == "lexical_atomic_same_row"


@pytest.mark.parametrize("query", [
    "load().select_for_update().get(pk=pk)",
    "load().filter(pk=pk).select_for_update().first()",
    "Thing.objects.unproved_transform().select_for_update().get(pk=pk)",
    "Thing.objects.select_for_update().unproved_transform().get(pk=pk)",
])
def test_local_lock_spine_cannot_bypass_unknown_query_provenance(query):
    (site,) = sites(command("def load():\n    return Thing.objects.using('replica')", query))
    assert certificate(site) is None
