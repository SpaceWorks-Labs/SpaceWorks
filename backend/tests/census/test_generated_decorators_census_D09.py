"""The generic application-decorator projection: holds on today's decorators, refuses each outside shape."""
import ast
import inspect
import textwrap

import pytest

from apps.events import runtime_admission, services_registration_preparation, services_write_boundary
from apps.events.contributions import api_common
from apps.integrations import fanout_jobs, notification_cutover, notifications_research
from apps.operations import notifications_p2 as operations_p2
from apps.payments.price_drop import preview
from tests.census.generated_decorators_census_D09 import Shape, derive
from tests.census.generated_source_census_D11 import tree

pytestmark = pytest.mark.area_api_contract

LIVE = (
    (api_common.canonical_member_not_found, "wrapped"), (operations_p2.safe_notification, "guarded"),
    (notification_cutover.guarded, "wrapped"), (notifications_research.safe_adapter, "guarded"),
    (fanout_jobs.deferred_fanout, "wrapper"), (preview.previewable, "wrapper"),
    (services_write_boundary.event_write, "wrapped"), (services_registration_preparation.ordinary_form, "wrapped"),
    (runtime_admission.boundary_scope, "wrapped"),
)


def outer(source):
    return next(node for node in ast.parse(textwrap.dedent(source)).body if isinstance(node, ast.FunctionDef))


@pytest.mark.parametrize("decorator,inner", LIVE, ids=lambda value: getattr(value, "__name__", value))
def test_every_covered_decorator_has_the_reviewed_shape_in_its_current_source(decorator, inner):
    shape = derive(tree(inspect.unwrap(decorator)), inner)
    assert isinstance(shape, Shape), shape
    assert shape.post_effects == ()  # none of them writes or hooks around the wrapped call by itself


GOOD = """
def deco(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        check(args)
        return function(*args, **kwargs)
    return wrapped
"""


def test_the_reference_shape_is_admitted_and_post_call_hooks_are_listed():
    assert derive(outer(GOOD), "wrapped") == Shape("function", 1, ())
    after = GOOD.replace("return function(*args, **kwargs)",
                         "value = function(*args, **kwargs)\n        transaction.on_commit(note)\n        return value")
    assert derive(outer(after), "wrapped").post_effects == (("on_commit", 5),)


def test_filling_a_set_made_in_the_decorator_is_no_write_but_any_other_update_is():
    seen = GOOD.replace("check(args)", "seen, rest = set(), {}\n        seen.update(args)")
    assert derive(outer(seen), "wrapped") == Shape("function", 1, ())
    for changed in ("rows = find(args)\n        rows.update(done=True)", "args.update(done=True)",
                    "rows = set()\n        rows = find(args)\n        rows.update(done=True)"):
        assert derive(outer(GOOD.replace("check(args)", changed)), "wrapped") == "deco writes directly (update)"


@pytest.mark.parametrize("source,fact", (
    (GOOD.replace("@wraps(function)\n    ", ""), "does not declare exactly one wrapped function"),
    (GOOD.replace("return function(*args, **kwargs)", "return None"), "never calls the function it wraps"),
    (GOOD.replace("return function(*args, **kwargs)", "function(*args)\n        return function(*args)"),
     "more than once on one path"),
    (GOOD.replace("return function(*args, **kwargs)", "for item in args:\n            function(item)"), "inside a loop"),
    (GOOD.replace("check(args)", "Row.objects.create(a=1)"), "writes directly (create)"),
    (GOOD.replace("check(args)", "transaction.on_commit(note)"), "runs on_commit before the wrapped call"),
))
def test_any_other_shape_refuses_with_its_own_fact(source, fact):
    assert fact in derive(outer(source), "wrapped")
