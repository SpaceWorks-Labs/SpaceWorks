"""D03 flow-family tests (round 2, wave 630): races and adversarial source regressions for
adapters/d03_flow.py. Each certificate is re-derived from source; every negative below must withhold it.
"""
import ast
import textwrap

import pytest
from django.db import transaction

from apps.boxes.models import Box
from tests.census.adapters import d03_flow as flow
from tests.census.adapters.d03_flow import TRY_FAMILIES, flow_certificate, row_locked
from tests.census.races_census_D03 import race
from tests.census.source_census_D03 import Writes, census
from tests.return_helpers import make_space

HEAD = "from django.db import transaction\n"


def sites_of(source, path="snippet.py"):
    tree = ast.parse(textwrap.dedent(source))
    visitor = Writes(path, tree, {"label"})
    visitor.visit(tree)
    return tree, visitor.sites


def one_box(slug):
    from apps.encryption.models import PiiMakerspaceWriteFence
    space = make_space(slug)
    PiiMakerspaceWriteFence.objects.get_or_create(makerspace_id=space.pk)
    return Box.objects.create(makerspace=space, label="L")


def append_twice(box, session):
    results = race(session, contended_row=(Box, box.pk))
    assert len(results) == 2
    box.refresh_from_db()
    assert box.label == "Lxx"  # a lost update would leave a single x


@pytest.mark.django_db(transaction=True)
def test_try_guarded_lock_serialises_two_sessions():
    box = one_box("d03-flow-try")

    def session(_):
        with transaction.atomic():
            try:
                row = Box.objects.select_for_update().get(pk=box.pk)
            except Box.DoesNotExist:
                raise
            row.label += "x"
            row.save(update_fields=["label"])
    append_twice(box, session)


def _append(row):
    row.label += "x"
    row.save(update_fields=["label"])


@pytest.mark.django_db(transaction=True)
def test_caller_locked_row_serialises_two_sessions():
    box = one_box("d03-flow-caller")

    def session(_):
        with transaction.atomic():
            row = Box.objects.select_for_update().get(pk=box.pk)
            _append(row)
    append_twice(box, session)


@pytest.mark.django_db(transaction=True)
def test_all_bindings_locked_serialises_two_sessions():
    box = one_box("d03-flow-bindings")

    def session(_):
        with transaction.atomic():
            row = Box.objects.select_for_update().get(pk=box.pk)
            row = Box.objects.select_for_update().get(pk=row.pk)
            row.label += "x"
            row.save(update_fields=["label"])
    append_twice(box, session)


TRY = HEAD + """
@transaction.atomic
def f(pk):
    try:
        row = Box.objects.select_for_update().get(pk=pk)
    except Box.DoesNotExist:
        {handler}
    row.label = "x"
    row.save(update_fields=["label"])
"""


def test_try_guard_requires_every_handler_to_raise_or_return():
    for handler, expected in (("raise", True), ("return None", True), ("pass", False), ("print(1)", False)):
        _, sites = sites_of(TRY.format(handler=handler))
        assert [row_locked(s) for s in sites] == [expected], handler


def test_try_guard_refuses_unlocked_get():
    _, sites = sites_of(TRY.format(handler="raise").replace(".select_for_update()", ""))
    assert [row_locked(s) for s in sites] == [False]


BINDINGS = HEAD + """
@transaction.atomic
def f(pk):
    row = Box.objects.select_for_update().get(pk=pk)
    {second}
    row.label = "x"
    row.save(update_fields=["label"])
"""


def test_all_bindings_must_be_locked_rows():
    cases = (("row = Box.objects.select_for_update().get(pk=pk + 1)", "all_bindings_locked_row"),
             ("row = Box.objects.get(pk=pk + 1)", None), ("row = None", None),
             ("for row in Box.objects.all(): pass", None))
    for second, expected in cases:
        _, sites = sites_of(BINDINGS.format(second=second))
        assert flow.all_bindings_locked(sites[0]) is (expected is not None), second


CALLEE = HEAD + """
def helper(row):
    row.label = "y"
    row.save(update_fields=["label"])
"""
CALLER = """
@transaction.atomic
def {name}(pk):
    row = Box.objects.{lock}get(pk=pk)
    {call}
"""


def classify(*callers):
    """Certify the callee save in `helper` against a synthetic repository (patched census, caches cleared)."""
    source = CALLEE + "".join(CALLER.format(**c) for c in callers) + (callers[-1].get("tail", "") if callers else "")
    tree, sites = sites_of(source)
    saves = [s for s in sites if s.owner.name == "helper"]
    original = flow.census
    flow.census = lambda: ({"snippet.py": tree}, (), tuple(sites))
    flow.reference_index.cache_clear()
    flow.tree_parents.cache_clear()
    try:
        return flow.flow_certificate(saves[0])
    finally:
        flow.census = original
        flow.reference_index.cache_clear()
        flow.tree_parents.cache_clear()


def caller(name="one", lock="select_for_update().", call="helper(row)", tail=""):
    return {"name": name, "lock": lock, "call": call, "tail": tail}


def test_caller_locked_requires_every_caller_to_lock():
    assert classify(caller("one"), caller("two")) == "caller_locked_row"
    assert classify(caller("one"), caller("two", lock="")) is None
    assert classify(caller("one", call="helper(row=row)")) == "caller_locked_row"
    assert classify(caller("one", call="transaction.on_commit(lambda: helper(row))")) is None
    assert classify(caller("one", call="helper(Box())")) is None


def test_caller_locked_refuses_escaping_references():
    assert classify(caller("one", tail="\nHOOKS = [helper]\n")) is None
    assert classify(caller("one", tail="\nNAME = 'helper'\n")) is None
    assert classify(caller("one", tail="\ndef helper(other):\n    return other\n")) is None


SITES = census()[2]


def test_every_flow_family_has_a_test_and_credits_sites():
    credited = {}
    for site in SITES:
        key = flow_certificate(site)
        if key:
            credited.setdefault(key, []).append(site.key)
    for key, (test, _) in TRY_FAMILIES.items():
        assert test in globals(), key
        assert credited.get(key), f"flow family {key} credits no site; remove it"
