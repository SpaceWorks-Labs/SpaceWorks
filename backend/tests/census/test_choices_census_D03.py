"""Choice resolution must prove actual scalar inequality, not enum spelling."""
import ast
from textwrap import dedent

import pytest

from tests.census.adapters.d03_constants import ChoiceLiterals, UNKNOWN, literal
from tests.census.proof_census_D03 import certificate
from tests.census.source_census_D03 import Writes

PATH = "apps/example/service.py"
MODEL = '''
from django.db import models
class Thing(models.Model):
    class State(models.TextChoices):
        OPEN = 'open', 'Open'
        CLOSED = 'closed', 'Closed'
'''


def site(source):
    tree = ast.parse(dedent(source))
    visitor = Writes(PATH, tree, {"state", "count"})
    visitor.visit(tree)
    (result,) = visitor.sites
    return result


@pytest.mark.parametrize("before, after, expected", [
    ("Thing.State.OPEN", "Thing.State.CLOSED", "same_column_conditional_update"),
    ("Thing.State.OPEN", "Thing.State.OPEN", None),
    ("'open'", "Thing.State.CLOSED", "same_column_conditional_update"),
    ("Thing.State.OPEN", "'closed'", "same_column_conditional_update"),
    ("Thing.State.UNKNOWN", "Thing.State.CLOSED", None),
])
def test_inline_choices_extend_only_the_existing_equality_cas(before, after, expected):
    candidate = site(MODEL + f"\ndef change():\n    Thing.objects.filter(state={before}).update(state={after})")
    assert certificate(candidate) == expected


@pytest.mark.parametrize("extra, arguments", [
    ("", "Thing"),
    ("    Thing = other\n", ""),
    ("    if flag:\n        Thing = other\n", ""),
    ("    del Thing\n", ""),
])
def test_parameter_and_local_shadowing_never_resolve_to_the_model(extra, arguments):
    candidate = site(MODEL + f"\ndef change({arguments}):\n{extra}"
                     "    Thing.objects.filter(state=Thing.State.OPEN).update(state=Thing.State.CLOSED)")
    assert certificate(candidate) is None


@pytest.mark.parametrize("model", [
    MODEL.replace("models.TextChoices", "UnknownEnum"),
    MODEL + "\nThing = replacement\n",
    MODEL.replace("class State(models.TextChoices):", "@decorate\n    class State(models.TextChoices):"),
    MODEL + "\nmodels = replacement\n",
    MODEL + "\nThing.State = replacement\n",
    MODEL.replace("OPEN = 'open', 'Open'", "OPEN = computed(), 'Open'"),
    MODEL.replace("CLOSED = 'closed', 'Closed'", "CLOSED = 'open', 'Closed'"),
    MODEL.replace("CLOSED = 'closed', 'Closed'", "CLOSED = 'closed', 'Closed'\n        def custom(self):\n            return self"),
])
def test_ambiguous_dynamic_equal_or_custom_enum_values_are_unknown(model):
    candidate = site(model + "\ndef change():\n"
                     "    Thing.objects.filter(state=Thing.State.OPEN).update(state=Thing.State.CLOSED)")
    assert certificate(candidate) is None


def test_relative_import_reexports_and_aliases_follow_actual_source():
    candidate = site("from .models import Thing as Target\n"
                     "def change():\n    Target.objects.filter(state=Target.State.OPEN).update(state=Target.State.CLOSED)")
    sources = ChoiceLiterals({
        "apps/example/models.py": ast.parse("from .models_thing import Thing"),
        "apps/example/models_thing.py": ast.parse(dedent(MODEL)),
    })
    expr = ast.parse("Target.State.OPEN", mode="eval").body
    assert literal(candidate, expr, sources) == "open"
    sources.trees["apps/example/models_thing.py"] = ast.parse(dedent(MODEL.replace("'open'", "'changed'")))
    assert literal(candidate, expr, sources) == "changed"
    sources.trees["apps/example/models_thing.py"] = ast.parse("from .models import Thing")
    assert literal(candidate, expr, sources) is UNKNOWN


def test_module_alias_and_integer_choices_are_scalar_values():
    candidate = site(MODEL.replace("models.TextChoices", "models.IntegerChoices")
                     .replace("'open'", "1").replace("'closed'", "2")
                     + "\nState = Thing.State\ndef change():\n"
                     "    Thing.objects.filter(state=State.OPEN).update(state=State.CLOSED)")
    assert certificate(candidate) == "same_column_conditional_update"


@pytest.mark.parametrize("query", [
    "Thing.objects.filter(state__in=[Thing.State.OPEN])",
    "Thing.objects.filter(pk=Other.objects.filter(state=Thing.State.OPEN))",
    "Thing.objects.filter(state=Thing.State.OPEN)",
])
def test_range_nested_and_partial_multifield_guards_do_not_prove_cas(query):
    candidate = site(MODEL + f"\ndef change():\n    {query}.update(state=Thing.State.CLOSED, count=1)")
    assert certificate(candidate) is None


def test_enclosing_function_parameter_shadows_module_choice_class():
    candidate = site(MODEL + "\ndef outer(Thing):\n    def change():\n"
                     "        Thing.objects.filter(state=Thing.State.OPEN).update(state=Thing.State.CLOSED)")
    assert certificate(candidate) is None
