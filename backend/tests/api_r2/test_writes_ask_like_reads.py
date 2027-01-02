"""Decision 2471: what a token, an app connection or a phone may not read, it may not change either, and no answer of a
write gives back what only such a read shows.

Worked out from the routes and the API schema, so a new write is held to it without being listed:
1. a write on the address of a guarded read, or below it, asks for the same session as the read;
2. so does a write that answers with a schema part that only guarded reads use.
On a member's own addresses (`/member/`) the question is about tokens and app connections only: a person's own money opens
on their own phone (decision 2458).
"""
import functools
import re

import pytest

from tests.api_r2.mobile_api_rows import ROOT, operations, schema, short
from tests.api_r2.native_session_checks import ALWAYS, FULL, OWN, STEP, view_checks
from tests.api_r2.spa_staff_routes import match_for

pytestmark = pytest.mark.skipif(not (ROOT / "frontend" / "openapi-schema.json").exists(), reason="needs a full checkout")
ANYONE, NO_TOKEN, BROWSER = range(3)
#: A POST that only reads: a link to a file, or details shown once.
READS_BY_POST = re.compile(r"/(reveal|download|download-url|download-ticket)/?$")
#: (METHOD, path): why this write may ask for less than the read. Empty on purpose; each entry needs a decision.
EXCEPTIONS = {}


def _parts(node, found):
    """The names of the schema components below ``node``, without lists of choices."""
    components = schema()["components"]["schemas"]
    for value in node.values() if isinstance(node, dict) else node if isinstance(node, list) else ():
        _parts(value, found)
    name = node["$ref"].rsplit("/", 1)[-1] if isinstance(node, dict) and "$ref" in node else None
    if name and name not in found and "properties" in components[name]:
        found.add(name)
        _parts(components[name], found)
    return found


def _asks(method, path):
    match = match_for(path)[1]
    view = getattr(match.func, "view_class", None) or getattr(match.func, "cls", None)
    actions = getattr(view, "actions", None) or getattr(match.func, "actions", None) or {}
    checks = view_checks(view, actions.get(method.lower(), method.lower()), method)
    if checks.get(FULL) == ALWAYS:
        return BROWSER
    return NO_TOKEN if ALWAYS in (checks.get(OWN), checks.get(STEP)) else ANYONE  # a recent proof refuses tokens too


@functools.lru_cache(None)
def _operations():
    """(method, path, session it asks for, schema parts of its success answers)"""
    return [(method, short(path), _asks(method, path),
             _parts([answer.get("content", {}) for status, answer in operation["responses"].items() if status[0] == "2"], set()))
            for method, path, operation in operations()]


def _shape(path):
    return re.sub(r"\{[^}]*\}", "{}", path).rstrip("/") + "/"


def _is_read(method, path):
    return method == "GET" or bool(READS_BY_POST.search(path))


def _needed(read_asks, path):
    return min(read_asks, NO_TOKEN) if path.startswith("/member/") else read_asks


def _weaker_writes(found):
    reads = [row for row in found if _is_read(*row[:2])]
    shown_by = {}
    for _method, _path, asks, parts in reads:
        for part in parts:
            shown_by[part] = min(asks, shown_by.get(part, BROWSER))
    weaker = {}
    for method, path, asks, parts in found:
        if _is_read(method, path):
            continue
        above = [(read_asks, f"GET {read}") for how, read, read_asks, _ in reads
                 if how == "GET" and _shape(path).startswith(_shape(read))]
        shown = [(shown_by[part], f"answers with {part}") for part in sorted(parts) if part in shown_by]
        reasons = [why for needed, why in above + shown if asks < _needed(needed, path)]
        if reasons:
            weaker[method, path] = reasons
    return weaker


def test_a_write_asks_for_the_session_of_the_read_it_belongs_to():
    found = _operations()
    assert sum(asks == BROWSER for _method, _path, asks, _parts_ in found) > 45
    weaker = _weaker_writes(found)
    assert {key: why for key, why in weaker.items() if key not in EXCEPTIONS} == {}, (
        "These writes ask for less than the read beside them. Ask for the same session, or add a decided exception.")
    assert set(EXCEPTIONS) <= set(weaker), "An exception that is no longer needed goes."


@pytest.mark.parametrize("path, by_address", [
    ("/admin/events/{id}/prize-payouts/", True), ("/admin/events/{id}/prize-payouts/{payout_id}/reverse/", True),
    ("/admin/events/{id}/prize-awards/{award_id}/fulfil/", False),
    ("/admin/makerspace/{makerspace_id}/finance/events/{event_id}/budget", True)])
def test_a_write_that_forgets_the_question_is_found(path, by_address):
    """The rule sees the write by its address, or by what it answers with."""
    found = [(method, at, ANYONE if at == path and method != "GET" else asks, parts) for method, at, asks, parts in _operations()]
    (reasons,) = _weaker_writes(found).values()
    assert any(why.startswith("GET " if by_address else "answers with ") for why in reasons)
