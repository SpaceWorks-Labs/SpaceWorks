"""Decision 581/558: prove from the handler source that a write reads NO caller input.

A DRF handler that never reads `request.data/body/POST/FILES/GET/query_params` and uses the request only for
the caller's identity (`request.user`, `auth`, `method`, `META`, `headers`) takes its whole input from the URL
path plus the authenticated session. Such a write has no body field to validate; the path object is bound and
scoped by the view (and every other census owns that). The proof is an AST walk run on every classification:

* every `request` use is an attribute from IDENTITY, or the `request` value of a `context={...}` handed to an
  output serializer, or the first argument of a `self.<helper>(request, ...)` whose OWN source passes the same
  walk (one level deep, helpers named in the view class);
* `self.request` / `<x>.request` reads and bare `request` hand-offs anywhere else keep the record open.

A later edit that makes the handler read the body or hand the request to anything unproven turns the record red.
"""
import ast
import inspect
import textwrap

IDENTITY = frozenset({"user", "auth", "method", "META", "headers"})


def _tree(function):
    source = textwrap.dedent(inspect.getsource(inspect.unwrap(getattr(function, "__func__", function))))
    return next(node for node in ast.walk(ast.parse(source))
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)))


def _request_names(tree):
    arguments = (*tree.args.posonlyargs, *tree.args.args, *tree.args.kwonlyargs)
    return {arg.arg for arg in arguments if "request" in arg.arg}


def _parents(tree):
    return {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}


def _is_context_value(node, parents):
    parent = parents.get(node)
    grand = parents.get(parent)
    return isinstance(parent, ast.Dict) and node in parent.values and (
        isinstance(grand, ast.keyword) and grand.arg == "context")


def only_identity(function, view, depth=0):
    """True when `function` reads the request for identity only (see module docstring)."""
    try:
        tree = _tree(function)
    except (OSError, TypeError, StopIteration):
        return False
    names = _request_names(tree)
    if not names:
        return False
    parents = _parents(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "request":
            return False
        if not (isinstance(node, ast.Name) and node.id in names and isinstance(node.ctx, ast.Load)):
            continue
        parent = parents.get(node)
        if isinstance(parent, ast.Attribute) and parent.value is node:
            if parent.attr not in IDENTITY:
                return False
        elif _is_context_value(node, parents):
            continue
        elif (isinstance(parent, ast.Call) and node in parent.args and depth == 0
              and isinstance(parent.func, ast.Attribute) and isinstance(parent.func.value, ast.Name)
              and parent.func.value.id == "self"):
            helper = getattr(view, parent.func.attr, None)
            if not inspect.isroutine(helper) or not only_identity(helper, view, depth + 1):
                return False
        else:
            return False
    return True
