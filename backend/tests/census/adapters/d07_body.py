"""Path-sensitive body-read discovery for class/default-controlled actions (581)."""
import ast
import inspect
from functools import lru_cache

UNKNOWN = object()
BODY = frozenset({"data", "body", "POST", "FILES", "read"})


def value(node, constants, view_cls):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id, UNKNOWN)
    if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id in {"self", "cls"} and view_cls is not None):
        result = getattr(view_cls, node.attr, UNKNOWN)
        return result if isinstance(result, (type(None), bool, str, int, type)) else UNKNOWN
    if isinstance(node, ast.BoolOp):
        parts = [value(item, constants, view_cls) for item in node.values]
        known = [part for part in parts if part is not UNKNOWN]
        if isinstance(node.op, ast.And) and any(not part for part in known):
            return False  # One statically false conjunct decides `and`.
        if isinstance(node.op, ast.Or) and any(part for part in known):
            return True
        return (all(parts) if isinstance(node.op, ast.And) else any(parts)) if len(known) == len(parts) else UNKNOWN
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        left, right = value(node.left, constants, view_cls), value(node.comparators[0], constants, view_cls)
        if left is UNKNOWN or right is UNKNOWN:
            return UNKNOWN
        if isinstance(node.ops[0], ast.Is):
            return left is right
        if isinstance(node.ops[0], ast.IsNot):
            return left is not right
        # `self.operation == "offline"` on a class constant selects one branch
        # (PaymentWaiveView vs PaymentMarkOfflineView share one handler).
        if isinstance(node.ops[0], ast.Eq):
            return left == right
        if isinstance(node.ops[0], ast.NotEq):
            return left != right
    return UNKNOWN


def request_root(node):
    while isinstance(node, ast.Attribute):
        if node.attr == "request":
            return True
        node = node.value
    return isinstance(node, ast.Name) and node.id in {"request", "req", "raw_request", "_request"}


@lru_cache(maxsize=None)
def consumes_body(handler, view_cls=None):
    from tests.census.adapters.d07_source import helper_for, source

    seen = set()

    def scan(function, constants):
        function = inspect.unwrap(function)
        key = (function, tuple(sorted(constants.items())))
        if key in seen:
            return False
        seen.add(key)

        class Reads(ast.NodeVisitor):
            found = False

            def visit_If(self, node):
                test = value(node.test, constants, view_cls)
                if test is UNKNOWN:
                    self.generic_visit(node)
                else:
                    for statement in node.body if test else node.orelse:
                        self.visit(statement)

            def visit_Attribute(self, node):
                if node.attr in BODY and request_root(node.value):
                    self.found = True
                self.generic_visit(node)

            def visit_Call(self, node):
                if (isinstance(node.func, ast.Name) and node.func.id == "getattr" and len(node.args) > 1
                        and request_root(node.args[0]) and isinstance(node.args[1], ast.Constant)
                        and node.args[1].value in BODY):
                    self.found = True
                helper = helper_for(node.func, function, view_cls)
                if helper is not None:
                    parameters = list(inspect.signature(helper).parameters.values())
                    if isinstance(node.func, ast.Attribute) and parameters and parameters[0].name in {"self", "cls"}:
                        parameters = parameters[1:]
                    supplied = dict(zip((item.name for item in parameters), node.args))
                    supplied.update({item.arg: item.value for item in node.keywords if item.arg is not None})
                    facts = {}
                    for item in parameters:
                        fact = value(supplied[item.name], constants, view_cls) if item.name in supplied else item.default
                        if fact is not UNKNOWN and fact is not inspect.Parameter.empty and isinstance(fact, (type(None), bool, str, int)):
                            facts[item.name] = fact
                    if scan(helper, facts):
                        self.found = True
                self.generic_visit(node)

        visitor = Reads()
        visitor.visit(source(function))
        return visitor.found

    defaults = {name: parameter.default for name, parameter in inspect.signature(handler).parameters.items()
                if parameter.default is not inspect.Parameter.empty
                and isinstance(parameter.default, (type(None), bool, str, int))}
    return scan(handler, defaults)
