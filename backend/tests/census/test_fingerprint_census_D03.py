"""Portable fingerprints must preserve source drift without Python-version drift."""
import ast

import pytest

from tests.census.fingerprint_census_D03 import canonical_dump, fingerprint


COMMAND = "def command():\n    row.save(update_fields=['count'])\n"


def test_frozen_fingerprint_matches_the_original_314_ledger_format():
    # Golden value from Python 3.14; this test also runs unchanged on 3.12.
    assert fingerprint(ast.parse(COMMAND).body[0]) == (
        "772169d52a9eb24bda88afdc6303c4e762414bb7fdfe151b0420a38034591672")


@pytest.mark.parametrize("source", [
    "\n\ndef command():\n    # Same operation, different location.\n    row.save(update_fields=['count'])\n",
    'def command():\n    row.save(update_fields=["count"])\n',
])
def test_locations_comments_and_quote_style_do_not_change_review_identity(source):
    assert fingerprint(ast.parse(source).body[0]) == fingerprint(ast.parse(COMMAND).body[0])


@pytest.mark.parametrize("source", [
    "@transaction.atomic\n" + COMMAND,
    COMMAND.replace("row.save", "other.save"),
    COMMAND.replace("'count'", "'state'"),
    COMMAND.replace("['count']", "fields"),
    COMMAND.replace("['count']", "[]"),
    COMMAND.replace("['count']", "None"),
    COMMAND.replace("    row.save", "    row.count += 1\n    row.save"),
])
def test_changed_receiver_fields_decorator_or_body_cannot_inherit_a_review(source):
    assert fingerprint(ast.parse(source).body[0]) != fingerprint(ast.parse(COMMAND).body[0])


def test_none_literals_and_dictionary_expansion_are_not_optional_ast_fields():
    assert canonical_dump(ast.Constant(value=None)) == "Constant(value=None)"
    assert canonical_dump(ast.MatchSingleton(value=None)) == "MatchSingleton(value=None)"
    assert canonical_dump(ast.parse("{**values}", mode="eval").body) == (
        "Dict(keys=[None], values=[Name(id='values', ctx=Load())])")
    assert fingerprint(ast.parse("return None")) != fingerprint(ast.parse("return"))


def test_empty_and_optional_fields_use_a_frozen_format_without_ast_dump(monkeypatch):
    def runtime_dump(*args, **kwargs):
        raise AssertionError("D03 fingerprints must not depend on this runtime's ast.dump")

    monkeypatch.setattr(ast, "dump", runtime_dump)
    assert canonical_dump(ast.parse("def f():\n    pass\n")) == (
        "Module(body=[FunctionDef(name='f', args=arguments(), body=[Pass()])])")
