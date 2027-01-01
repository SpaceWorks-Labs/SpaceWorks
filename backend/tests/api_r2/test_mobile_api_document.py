"""`docs/mobile/MOBILE-API-0.12.0.md` says what the code does.

Another team builds the phone apps from this document. Every row of its tables is worked out again from the code (see
`mobile_api_rows`), and the routes, fields, error codes and tests named in its text must exist.
`MOBILE_API_WRITE=1` writes the tables; read the difference, a changed status is a change of access.
"""
import functools
import os
import re
from pathlib import Path

import pytest

from tests.api_r2.mobile_api_rows import (
    METHODS, ROOT, ROW, SECTIONS, operations, rows, schema, short, superadmin_operations,
)

DOCUMENT = ROOT / "docs" / "mobile" / "MOBILE-API-0.12.0.md"
pytestmark = pytest.mark.skipif(
    not (DOCUMENT.exists() and (ROOT / "frontend" / "openapi-schema.json").exists()), reason="needs a full checkout")
HEAD = "| Method | Path | operationId | Status | Note |\n|---|---|---|---|---|\n"
TABLES = "## Full parity table"
HISTORY = "## Every new or changed operation"
HISTORY_ROW = re.compile(r"^(\| [ncr]+ \| (\w+) \| `([^`]+)` \| )`([^`]+)`( \| .+)$", re.M)
VERBS = "GET|POST|PUT|PATCH|DELETE"


def _text():
    return DOCUMENT.read_text(encoding="utf8")


def _prose():
    return _text().split(TABLES)[0]


def _shape(path):
    return re.sub(r"\{[^}]*\}", "{}", path.split("?")[0]).rstrip("/")


@functools.lru_cache(None)
def _by_shape():
    found = {}
    for method, path, operation in operations():
        found.setdefault(_shape(short(path)), {})[method] = operation
    return found


def _named(method, path):
    """The operations a text means by `GET /path`, or by `.../end-of-path`."""
    if path.startswith("..."):
        return [item[method] for shape, item in _by_shape().items() if shape.endswith(_shape(path[3:])) and method in item]
    operation = _by_shape().get(_shape(path), {}).get(method)
    return [operation] if operation else []


def _write(found):
    text = _text()
    before, rest = text.split(TABLES, 1)
    intro, rest = rest.split("\n### ", 1)
    parts = [f"### {section} ({len(lines)})\n\n{HEAD}" + "\n".join(lines) + "\n\n" for section in SECTIONS
             if (lines := [row.line() for row in found if row.section == section])]
    ids = {(method, short(path)): operation["operationId"] for method, path, operation in operations()}
    history = HISTORY_ROW.sub(lambda hit: f"{hit[1]}`{ids.get((hit[2], hit[3]), hit[4])}`{hit[5]}",
                              HISTORY + rest.split(HISTORY, 1)[1])
    DOCUMENT.write_text(before + TABLES + intro + "\n" + "".join(parts) + history, encoding="utf8", newline="\n")


@pytest.mark.django_db
def test_every_row_says_what_the_code_does():
    found = rows()
    if os.environ.get("MOBILE_API_WRITE") == "1":
        _write(found)
    tables = _text().split(TABLES)[1].split(HISTORY)[0]
    written, expected = [hit[0] for hit in ROW.finditer(tables)], [row.line() for row in found]
    gone, new = sorted(set(written) - set(expected)), sorted(set(expected) - set(written))
    assert not gone and not new, "The document and the code differ.\nOnly in the document:\n" + "\n".join(
        gone[:20]) + "\nOnly in the code:\n" + "\n".join(new[:20])
    assert written == expected  # each row once, in order
    for section in SECTIONS:
        assert f"### {section} ({sum(row.section == section for row in found)})\n" in tables
    assert len(found) + len(superadmin_operations()) == sum(1 for _ in operations())


def test_the_dated_record_names_operations_that_exist():
    ids = {(method, short(path)): operation["operationId"] for method, path, operation in operations()}
    listed = HISTORY_ROW.findall(_text().split(HISTORY)[1])
    assert len(listed) == 763
    assert [row for row in listed if ids.get((row[1], row[2])) != row[3]] == []


def test_the_routes_in_the_text_exist_with_their_method():
    found = re.findall(rf"`((?:{VERBS})(?:\|(?:{VERBS}))*) ((?:\.\.\.)?/[^\s`]*)", _prose())
    assert len(found) > 60
    unknown = []
    for methods, path in found:
        variants = [path] if "[" not in path else [re.sub(r"\[.*\]", "", path), re.sub(r"[\[\]]", "", path)]
        unknown += [f"{method} {variant}" for method in methods.split("|") for variant in variants
                    if not _named(method, variant)]
    assert unknown == []


def _fields(part, seen=()):
    """Every property name below a schema, with the names of its alternatives together."""
    components = schema()["components"]["schemas"]
    if "$ref" in part:
        name = part["$ref"].rsplit("/", 1)[-1]
        return set() if name in seen else _fields(components[name], (*seen, name))
    found = set(part.get("properties", ()))
    for key in ("oneOf", "anyOf", "allOf"):
        for option in part.get(key, ()):
            found |= _fields(option, seen)
    return found


def test_the_request_fields_in_the_text_are_fields_of_the_route():
    """`POST /path {a, b?}` names fields the body has."""
    checked, wrong = 0, []
    for method, path, body in re.findall(rf"`({VERBS}) ((?:\.\.\.)?/[^\s`]*) \{{([^`]*)\}}`", _prose()):
        for operation in _named(method, path):
            content = (operation.get("requestBody") or {}).get("content", {})
            fields = set().union(*(_fields(kind["schema"]) for kind in content.values())) if content else set()
            names = re.findall(r"([a-z_]+)\??(?=\s*(?:[,:]|$))", re.sub(r"\{[^{}]*\}|\"[^\"]*\"", "", body))
            checked += len(names)
            wrong += [f"{method} {path}: {name}" for name in names if name not in fields]
    assert checked > 25 and wrong == []


WORD = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)+")


def _not_in_the_code(words):
    """The words that neither the schema, a name or text in the sources, nor a test file the document names has."""
    missing = words - set(WORD.findall(str(schema())))
    backend = ROOT / "backend"
    sources = [file for folder in ("config", "apps") for file in (backend / folder).rglob("*.py")]
    tests = [file for file in (backend / "tests").rglob("*.py") if file.stem in words or file.parent.name in words]
    for file in (*tests, *sources):
        if not missing:
            break
        missing -= {file.stem, *file.parent.parts}
        if file != Path(__file__).resolve():
            missing.difference_update(WORD.findall(file.read_text(encoding="utf8", errors="ignore")))
    return missing


def test_the_codes_fields_and_tests_in_the_text_exist_in_the_code():
    words = {word for code in re.findall(r"`([^`]+)`", _prose()) for word in re.findall(r"\b[a-z]+(?:_[a-z0-9]+)+\b", code)}
    # The text says that this code does not exist.
    assert len(words) > 100 and _not_in_the_code(words - {"step_up_required"}) == set()


def test_the_schema_methods_are_the_ones_the_rows_cover():
    assert {method for item in schema()["paths"].values() for method in item} <= {*METHODS, "parameters"}
