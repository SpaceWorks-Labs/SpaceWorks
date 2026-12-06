"""One callable adapter for reviewed half-open application/posting windows.

The source determines arguments and accessed fields; the reviewed contract
supplies semantic roles and literal outcomes. The oracle does not evaluate or
copy the implementation's condition. New operations need explicit review.
"""
import ast
from importlib import import_module
import inspect
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import APIException

from tests.census.adapters.d04_requests import MissingAdapter
from tests.census.inventory_census_D04 import BACKEND
from tests.census.scenarios_census_D04 import EDGE


def window_adapter(operation, *, opens, closes, constants, error, clock=False, terminal=None):
    path, name = operation.split("::")
    if "." in name:
        raise MissingAdapter(f"{operation}: nested closures require their owning workflow")
    tree = ast.parse((BACKEND / path).read_text(encoding="utf-8"))
    node = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
    attributes = {(item.value.id, item.attr) for item in ast.walk(node)
                  if isinstance(item, ast.Attribute) and isinstance(item.value, ast.Name)}
    assert {opens, closes, *constants, *((terminal,) if terminal else ())} <= attributes, operation

    def run(case, patch):
        module = import_module(path.removesuffix(".py").replace("/", "."))
        function = getattr(module, name)
        parameters = inspect.signature(function).parameters
        assert all(p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY) for p in parameters.values())
        start, end = case.bounds

        def invoke(at, *, changes=None, optional=False, event_end=None):
            values = {**constants, opens: None if optional else start, closes: None if optional else end}
            if terminal:
                values[terminal] = event_end or end + EDGE
            values.update(changes or {})
            arguments = {name: SimpleNamespace(**{field: value for (owner, field), value in values.items()
                                                 if owner == name}) for name in parameters if name != "now"}
            if clock:
                patch.setattr(module.timezone, "now", lambda: at)
            else:
                arguments["now"] = at
            return function(**arguments)

        for at, allowed in ((start - EDGE, False), (start, True), (end - EDGE, True),
                            (end, False), (end + EDGE, False)):
            if allowed:
                assert invoke(at) is None
            else:
                with pytest.raises(APIException) as caught:
                    invoke(at)
                assert (caught.value.status_code, caught.value.detail["code"]) == error
        for field in constants:
            with pytest.raises(APIException) as caught:
                invoke(start, changes={field: "closed"})
            assert (caught.value.status_code, caught.value.detail["code"]) == error
        if terminal:
            assert invoke(start, optional=True) is None
            with pytest.raises(APIException) as caught:
                invoke(start, optional=True, event_end=start)
            assert (caught.value.status_code, caught.value.detail["code"]) == error
    return run
