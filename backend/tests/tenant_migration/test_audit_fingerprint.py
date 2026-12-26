"""The export check must read the same code the same way on every Python version."""

import ast
import hashlib

import pytest

from apps.tenant_migration import audit_fingerprint, audit_reference_guards
from apps.tenant_migration.audit_fingerprint import canonical_dump, code_fingerprint

CALLS = (
    "record(actor, 'a', meta=meta)",
    "record()",
    "record(*args, **{'x': None, 'y': [], 'z': [None]})",
    "record(actor, f'{kind}.{name!r:>10}', meta={**extra, 'n': -1, 'b': b'x', 'e': ...})",
    "record(actor, lambda: None, meta={k: v for k, v in rows if v})",
)


def call(source):
    return ast.parse(source, mode="eval").body


@pytest.mark.parametrize("source", CALLS)
def test_the_spelling_is_the_one_the_reviewed_list_was_made_with(source):
    node = call(source)
    try:
        expected = ast.dump(node, show_empty=False)
    except TypeError:
        pytest.skip("this Python writes empty lists and cannot leave them out")
    assert canonical_dump(node) == expected


def test_the_fingerprint_is_fixed_for_every_python_version():
    # Written down, not computed: this value has to come out on 3.12 and on 3.14 alike.
    spelling = (
        "Call(func=Name(id='record', ctx=Load()), args=[List(ctx=Load()), Constant(value=None)], "
        "keywords=[keyword(value=Name(id='extra', ctx=Load()))])"
    )
    node = call("record([], None, **extra)")
    assert canonical_dump(node) == spelling
    assert code_fingerprint(node) == hashlib.sha256(spelling.encode()).hexdigest()


def test_the_export_check_does_not_use_the_version_dependent_spelling(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("ast.dump differs between Python versions")

    monkeypatch.setattr(ast, "dump", refuse)
    assert audit_fingerprint.ast is audit_reference_guards.ast is ast
    audit_reference_guards.validate_audit_meta_references()


def test_a_changed_call_changes_the_fingerprint():
    assert code_fingerprint(call("record(a, meta=x)")) != code_fingerprint(call("record(a, meta=y)"))
    assert code_fingerprint(call("record([])")) != code_fingerprint(call("record([None])"))
