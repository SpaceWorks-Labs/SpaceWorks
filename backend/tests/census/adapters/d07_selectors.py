"""Non-pk path selectors, derived from the handler's own data flow.

Two code-derived bindings beyond `pk=`/`id=` lookups (d07_source.selector_models):

* field lookups: `Model.objects.filter(event=e, slot=slot)` binds the local row's
  `slot`; `sponsor_id=x` is a foreign key, so x is a pk of the RELATED model.
* finite vocabularies: `SPECS.get(list_key)`, `if key not in FORMS: raise`,
  `if role == ATTENDEE: <no raise>` bind a value the code itself ACCEPTS; a
  value only a refusing branch tests is never bound (review R1 finding 3).

Nothing here sends a request or decides a response; ambiguity stays an adapter gap.
"""
import ast
from functools import lru_cache

from django.core.exceptions import FieldDoesNotExist

from tests.census.adapters.d07_source import UNKNOWN, static_value, uses, walk_selector


@lru_cache(maxsize=None)
def selector_fields(handler, selector, view_cls=None):
    """{(model, attribute)} where attribute is "pk" for FK lookups."""
    from tests.census.adapters.d07_models import model_reference

    found = set()
    for _function, tree, namespace, assignments, names in walk_selector(handler, selector, view_cls):
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            for keyword in node.keywords:
                if keyword.arg is None or keyword.arg in {"pk", "id"} or not uses(keyword.value, names, view_cls):
                    continue
                name, _sep, lookup = keyword.arg.partition("__")
                if lookup not in {"", "exact"}:
                    continue
                model = model_reference(node, namespace, assignments)
                if model is None:
                    continue
                try:
                    field = model._meta.get_field(name)
                except FieldDoesNotExist:
                    continue
                if field.is_relation and field.concrete and (field.many_to_one or field.one_to_one):
                    found.add((field.related_model, "pk"))  # FK / OneToOne: x is the related pk
                elif not field.is_relation:
                    found.add((model, field.attname))
    return frozenset(found)


def _members(container):
    if isinstance(container, dict):
        return tuple(container)
    if isinstance(container, (tuple, list, frozenset, set)):
        return tuple(sorted(container, key=repr)) if isinstance(container, (set, frozenset)) else tuple(container)
    return ()


def _refuses(body):
    """A branch that refuses: a top-level raise (Http404/NotFound/PermissionDenied...)."""
    return any(isinstance(statement, ast.Raise) for statement in body)


def _admits(body):
    """A branch that neither raises nor returns early anywhere inside it."""
    return not any(isinstance(node, (ast.Raise, ast.Return)) for statement in body for node in ast.walk(statement))


def _accepted(node, parents):
    """Values of `==`/`!=`/`in`/`not in` count only with a readable ACCEPT polarity.

    Review R1 finding 3: `if key == "legacy": raise Http404` names the REFUSED
    value. Accept: `!=`/`not in` directly testing an If whose body raises, and
    `==`/`in` directly testing an If whose body neither raises nor returns.
    Anything else (BoolOp, assert, comprehension, unknown body) is skipped.
    """
    parent = parents.get(node)
    if not isinstance(parent, ast.If) or parent.test is not node:
        return False
    if isinstance(node.ops[0], (ast.NotEq, ast.NotIn)):
        return _refuses(parent.body)
    return _admits(parent.body)


@lru_cache(maxsize=None)
def selector_vocabulary(handler, selector, view_cls=None):
    """Candidate value tuples, in source order, from the code's own ACCEPTING checks."""
    found = []
    for _function, tree, namespace, _assignments, names in walk_selector(handler, selector, view_cls):
        parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        nodes = sorted((node for node in ast.walk(tree) if hasattr(node, "lineno")),
                       key=lambda node: (node.lineno, node.col_offset))
        for node in nodes:
            values = ()
            if isinstance(node, ast.Compare) and len(node.ops) == 1 and uses(node.left, names, view_cls):
                other = static_value(node.comparators[0], namespace)
                if other is UNKNOWN or not _accepted(node, parents):
                    continue
                if isinstance(node.ops[0], (ast.Eq, ast.NotEq)) and isinstance(other, (str, int)):
                    values = (other,)  # `== v` admitting, or `!= v` refusing everything else
                elif isinstance(node.ops[0], (ast.In, ast.NotIn)):
                    values = _members(other)
            elif isinstance(node, ast.Subscript) and uses(node.slice, names, view_cls):
                values = _members(static_value(node.value, namespace))
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get"
                  and node.args and uses(node.args[0], names, view_cls)):
                owner = static_value(node.func.value, namespace)
                values = _members(owner) if isinstance(owner, dict) else ()
            values = tuple(value for value in values if isinstance(value, (str, int)) and not isinstance(value, bool))
            if values:
                found.append(values)
    return tuple(found)


def vocabulary_value(handler, selector, view_cls, converter):
    """The first value of the first check, valid for the path converter."""
    import re
    pattern = {"int": r"[0-9]+", "slug": r"[-a-zA-Z0-9_]+", "str": r"[^/]+", "uuid": None}.get(converter)
    if pattern is None:
        return None
    for values in selector_vocabulary(handler, selector, view_cls):
        for value in values:
            if re.fullmatch(pattern, str(value)):
                return int(value) if converter == "int" else value
    return None
