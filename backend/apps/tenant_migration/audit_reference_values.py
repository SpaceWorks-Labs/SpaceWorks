"""Which audit metadata values are, or are built from, the id of a row."""
import ast

# Calls that hand their argument on, whole or item by item. Any other call answers with something else.
_CONVERTERS = frozenset({"str", "int", "list", "tuple", "set", "sorted", "join"})

# Values that are named like an id and are none: a membership form's own question key, chosen by staff.
NOT_ROW_IDS = frozenset(
    [(f"membership.application_file_{verb}", "question") for verb in ("attached", "removed", "viewed")]
    # The payment provider's own event id: it names nothing in this database and travels unchanged.
    + [("payment.money_unbooked", "provider_event"), ("payment.money_for_moved_space", "provider_event")])


def _id_name(name):
    return name in {"id", "pk"} or name.endswith(("_id", "_ids"))


def looks_like_audit_id(key, value):
    """An id by its name (id/_id/_ids), or a value built from one under any name."""
    return key == "id" or key.endswith(("_id", "_ids")) or built_from_id(value)


def built_from_id(value):
    """``.pk``, ``.id``, ``x_id`` or ``values_list("id")`` anywhere the value itself comes from.

    A count, a comparison, a condition, a hash and a nested mapping (its keys are read one by one) hold no id.
    """
    if isinstance(value, ast.Attribute):
        return _id_name(value.attr)
    if isinstance(value, ast.IfExp):
        return built_from_id(value.body) or built_from_id(value.orelse)
    if isinstance(value, ast.Subscript):
        return built_from_id(value.value)
    if isinstance(value, (ast.Compare, ast.Dict, ast.DictComp)):
        return False
    if isinstance(value, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
        return built_from_id(value.elt)
    if isinstance(value, ast.Call):
        name = _called(value)
        if name == "values_list":
            return any(_id_name(column) for column in _columns(value))
        return name in _CONVERTERS and any(built_from_id(item) for item in value.args)
    return any(built_from_id(child) for child in ast.iter_child_nodes(value))


def queried_id_columns(value):
    """The id columns of a list of mappings read with ``.values("id", ...)``."""
    while isinstance(value, ast.Call) and _called(value) in {"list", "tuple"} and value.args:
        value = value.args[0]
    if isinstance(value, ast.Call) and _called(value) == "values":
        return [column for column in _columns(value) if _id_name(column)]
    return []


def _called(call):
    return call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", "")


def _columns(call):
    return [item.value for item in call.args if isinstance(item, ast.Constant) and isinstance(item.value, str)]
