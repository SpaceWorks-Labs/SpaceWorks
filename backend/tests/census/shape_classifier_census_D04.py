"""Host-side static shape classifier for the open D04 rows (round 6). Run: python tests/census/shape_classifier_census_D04.py

Never imported by the census. It stubs the third-party imports the registry pulls in (no Django, no pytest) so
the open rows can be listed on the host, then buckets every open row by its time SHAPE read from its own source.
"""
import ast
import sys
from collections import Counter, defaultdict
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
CMP = ("__lt", "__lte", "__gt", "__gte")


def install_stubs():
    import datetime
    import importlib.abc
    import importlib.machinery
    import zoneinfo
    from unittest.mock import MagicMock

    class Stub(importlib.abc.MetaPathFinder, importlib.abc.Loader):
        def find_spec(self, name, path, target=None):
            top = name.split(".")[0]
            if top in ("tests", "apps", "config") or top in sys.stdlib_module_names:
                return None
            if importlib.machinery.PathFinder.find_spec(top, [p for p in sys.path if p != str(BACKEND)]):
                return None
            return importlib.machinery.ModuleSpec(name, self, is_package=True)

        def create_module(self, spec):
            module = MagicMock()
            module.__path__, module.__name__, module.__spec__, module.__loader__ = [], spec.name, spec, self
            return module

        def exec_module(self, module):
            pass

    sys.meta_path.insert(0, Stub())
    sys.path.insert(0, str(BACKEND))
    real = zoneinfo.ZoneInfo

    def zone(key, *args):
        try:
            return real(key)
        except Exception:
            return datetime.timezone.utc
    zoneinfo.ZoneInfo = zone


_TREES = {}


def tree_of(path):
    if path not in _TREES:
        if len(_TREES) > 64:
            _TREES.clear()
        _TREES[path] = ast.parse((BACKEND / path).read_text(encoding="utf-8-sig"))
    return _TREES[path]


def function_node(key):
    path, _, qualified = key.partition("::")
    tree = tree_of(path)
    node = tree
    for part in qualified.split("."):
        node = next((n for n in ast.iter_child_nodes(node)
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == part), None)
        if node is None:
            return None
    return node


def own_nodes(function):
    pending = list(function.body) + list(function.decorator_list)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        yield node
        pending.extend(ast.iter_child_nodes(node))


def last(node):
    return (node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", ""))


def shape(key, function):
    """Tuple of orthogonal features; the bucket is the tuple."""
    clocks, compares, writes, extra = set(), set(), set(), set()
    params = {a.arg for a in function.args.args + function.args.kwonlyargs}
    for node in own_nodes(function):
        if isinstance(node, ast.Call):
            name = last(node.func)
            if name == "now" or name == "utcnow":
                clocks.add("now")
            elif name in ("localdate", "today"):
                clocks.add("localdate")
            elif name in ("to_local", "localtime", "local_now"):
                clocks.add("to_local")
            elif name in ("local_day_bounds", "month_start", "_month_start", "fy_bounds"):
                clocks.add("day_bounds")
            elif name == "timedelta":
                extra.add("timedelta")
            elif name in ("update", "delete", "save", "create", "bulk_update", "bulk_create", "update_or_create"):
                writes.add("write")
            elif name == "date":
                clocks.add("date()")
            elif name == "shared_task" or name == "task":
                extra.add("task")
            for kw in node.keywords:
                if kw.arg and kw.arg.endswith(CMP):
                    compares.add("query" + kw.arg[kw.arg.rindex("__"):])
        elif isinstance(node, ast.Compare):
            text = ast.unparse(node)
            if any(t in text for t in ("now", "today", "at", "due", "expir", "deadline")) and any(
                    isinstance(o, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for o in node.ops):
                compares.add("cmp")
        elif isinstance(node, ast.Name) and node.id in ("now", "at", "today", "when") and node.id in params:
            clocks.add("param:" + node.id)
    for d in function.decorator_list:
        if "task" in ast.unparse(d):
            extra.add("task")
    q = [c for c in compares if c.startswith("query")]
    if q:
        compares = (compares - set(q)) | {"query"}
    if not clocks and "param" not in "".join(clocks):
        clocks.add("none")
    return (",".join(sorted(clocks)), ",".join(sorted(compares)) or "-", "W" if writes else "R",
            ",".join(sorted(extra)) or "-")


def open_rows():
    install_stubs()
    import tests.census.registry_census_D04 as registry
    return {k: v for k, v in registry.proof_gaps().items() if k not in registry.CASES}


def main():
    rows = open_rows()
    buckets = defaultdict(list)
    for key in sorted(rows):
        if key.startswith("beat::"):
            buckets[("beat", "-", "-", "-")].append(key)
            continue
        node = function_node(key)
        buckets[shape(key, node) if node is not None else ("missing", "-", "-", "-")].append(key)
    print("open rows:", len(rows))
    for bucket, keys in Counter({b: len(k) for b, k in buckets.items()}).most_common(15):
        print(f"{keys:5d}  clock={bucket[0]:28s} cmp={bucket[1]:10s} {bucket[2]} extra={bucket[3]}")
    if "--dump" in sys.argv:
        for bucket, keys in sorted(buckets.items()):
            print("##", bucket, len(keys))
            for k in keys:
                print("  ", k)


if __name__ == "__main__":
    main()
