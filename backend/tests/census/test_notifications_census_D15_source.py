"""Source inventory for D15. Discovery imports no application or test modules.

Aliases and explicit re-export barrels resolve to their defining function. Dynamic
calls remain explicit obligations; lexical reachability is never runtime proof.
"""
import ast
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import pytest

pytestmark = pytest.mark.area_notifications

BACKEND = Path(__file__).resolve().parents[2]
APPS = BACKEND / "apps"
SINKS = frozenset({
    "apps.integrations.notification_outbox.emit", "apps.integrations.notify.notify_lifecycle",
    "apps.integrations.dispatch_outbox.dispatch_email", "apps.notifications.emit.emit_notification",
    "apps.integrations.dispatch_channels.dispatch_channel",
    "apps.operations.notifications_p2.direct_mail_unless_routed",
    "apps.integrations.platform_mail_intents.queue", "apps.integrations.security_purpose.queue",
    "apps.notifications.models_inbox.NotificationInboxRow.objects.get_or_create",
})
STATE_FIELDS = frozenset({"status", "state", "access_status", "review_status", "lifecycle_state", "role", "track"})


def reviewed_dump(node):
    """Keep the reviewed 3.14 spelling on 3.12, whose ast.dump includes empty lists.

    Retain every populated field and required None (e.g. a literal None); omit
    only empty list fields and optional None, independently of interpreter defaults.
    """
    if isinstance(node, ast.AST):
        fields = []
        for name, value in ast.iter_fields(node):
            if isinstance(value, list) and not value:
                continue
            if value is None and getattr(type(node), name, ...) is None:
                continue
            fields.append(name + "=" + reviewed_dump(value))
        return type(node).__name__ + "(" + ", ".join(fields) + ")"
    if isinstance(node, list):
        return "[" + ", ".join(reviewed_dump(value) for value in node) + "]"
    return repr(node)


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        root = dotted(node.value)
        return root + "." + node.attr if root else ""
    return ""


def imports(tree, module, *, package=False):
    result = {}
    package_parts = module.split(".") if package else module.split(".")[:-1]
    pending = [tree]
    while pending:
        node = pending.pop()
        pending.extend(child for child in ast.iter_child_nodes(node)
            if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))
        if isinstance(node, ast.ImportFrom):
            prefix = ".".join(package_parts[:len(package_parts) - node.level + 1]) if node.level else ""
            base = ".".join(part for part in (prefix, node.module) if part)
            for item in node.names:
                if item.name != "*":
                    result[item.asname or item.name] = base + "." + item.name
        elif isinstance(node, ast.Import):
            for item in node.names:
                result[item.asname or item.name.split(".")[0]] = item.name if item.asname else item.name.split(".")[0]
    return result


def resolve(name, aliases):
    head, _, tail = name.partition(".")
    return aliases.get(head, head) + ("." + tail if tail else "")


def canonical(name, modules):
    seen = set()
    while name not in seen:
        seen.add(name)
        module, _, member = name.rpartition(".")
        data = modules.get(module)
        if not data or member not in data[0]:
            break
        name = data[0][member]
    return name


def owners(tree, *, include_classes=False):
    def visit(node, path):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                owner = path + (child.name,)
                if include_classes or not isinstance(child, ast.ClassDef):
                    yield ".".join(owner), child
                yield from visit(child, owner)
            else:
                yield from visit(child, path)
    yield from visit(tree, ())


def own_calls(node):
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(child, ast.Call):
            yield child
        yield from own_calls(child)


@lru_cache(maxsize=1)
def inventory():
    modules = {}
    for path in sorted(APPS.rglob("*.py")):
        if "migrations" in path.parts or "__pycache__" in path.parts:
            continue
        relative = path.relative_to(BACKEND).with_suffix("")
        package = relative.name == "__init__"
        module = ".".join(relative.parts[:-1] if package else relative.parts)
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        modules[module] = (imports(tree, module, package=package), path.relative_to(BACKEND).as_posix(), package)
    functions, sites, writers, edges, states, registrations = {}, {}, {}, set(), {}, {}
    for module, (aliases, path, package) in modules.items():
        tree = ast.parse((BACKEND / path).read_text(encoding="utf-8-sig"))
        for choice_name, choice in owners(tree, include_classes=True):
            if isinstance(choice, ast.ClassDef) and any(dotted(base).split(".")[-1] in {
                    "TextChoices", "IntegerChoices", "Enum"} for base in choice.bases):
                states[path + "::" + choice_name] = sha256(reviewed_dump(choice).encode()).hexdigest()
        owned = dict(owners(tree))
        local = {name: module + "." + name for name in owned if "." not in name}
        for owner, node in owned.items():
            identity = path + "::" + owner
            qualified = module + "." + owner
            owner_aliases = {**local, **aliases, **imports(node, module, package=package)}
            parts = owner.split(".")
            for size in range(1, len(parts) + 1):
                scope_name = ".".join(parts[:size])
                scope = owned.get(scope_name)
                if scope is not None:
                    owner_aliases.update(imports(scope, module, package=package))
                    owner_aliases.update({child.name: module + "." + scope_name + "." + child.name
                        for child in scope.body if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))})
            sinks = []
            audits = []
            registered = False
            for call in own_calls(node):
                callee = canonical(resolve(dotted(call.func), owner_aliases), modules)
                if callee:
                    edges.add((qualified, callee))
                if callee in SINKS or "NotificationInboxRow.objects." in dotted(call.func):
                    sinks.append((callee or dotted(call.func), reviewed_dump(call)))
                if callee in {"apps.audit.services.record", "apps.audit.services_write.record"}:
                    audits.append(reviewed_dump(call))
                if callee in {"apps.integrations.notification_sources.register_source", "apps.integrations.delivery_sources.register"}:
                    registered = True
            digest = sha256(reviewed_dump(node).encode()).hexdigest()
            declared = [n for item in tree.body if isinstance(item, (ast.Assign, ast.AnnAssign)) for n in ast.walk(item)]
            strings = frozenset(n.value for n in [*ast.walk(node), *declared]
                if isinstance(n, ast.Constant) and isinstance(n.value, str))
            functions[qualified] = (identity, digest, strings)
            if sinks:
                sites[identity] = (digest, tuple(sink for sink, _ in sinks))
            assigned = any(isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and n.attr in STATE_FIELDS
                for n in ast.walk(node))
            bulk = any(isinstance(call.func, ast.Attribute) and call.func.attr in {"update", "create", "bulk_update", "execute"}
                and (any(kw.arg in STATE_FIELDS for kw in call.keywords)
                     or any(isinstance(n, ast.Constant) and isinstance(n.value, str)
                         and any(field in n.value for field in STATE_FIELDS) for n in ast.walk(call)))
                for call in own_calls(node))
            if audits or assigned or bulk:
                writers[identity] = digest
            if registered:
                registrations[identity] = digest
    # Pin all immediate callers of a producer as well as the producer itself.
    producer_names = {name for name, (identity, _, _) in functions.items() if identity in sites}
    callers = {functions[caller][0]: functions[caller][1]
               for caller, callee in edges if callee in producer_names and caller in functions}
    return {"sites": sites, "writers": writers, "callers": callers, "states": states, "registrations": registrations,
            "edges": edges, "functions": functions}


def manifest(field):
    result = {}
    for path in sorted(Path(__file__).parent.glob("test_notifications_census_D15_rows_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == field.upper() for t in node.targets):
                for key, value in ast.literal_eval(node.value):
                    assert key not in result, (field, key)
                    result[key] = value
    return result


def assert_exact(actual, reviewed):
    added = set(actual) - set(reviewed)
    stale = set(reviewed) - set(actual)
    changed = {key for key in set(actual) & set(reviewed) if actual[key] != reviewed[key]}
    assert not (added or stale or changed), {"new": sorted(added), "stale": sorted(stale), "changed": sorted(changed)}


def reachable(data, start, target):
    edges = data.get("adjacency")
    if edges is None:
        edges = {}
        for caller, callee in data["edges"]:
            edges.setdefault(caller, set()).add(callee)
        data["adjacency"] = edges
    pending, seen = [start], set()
    while pending:
        node = pending.pop()
        if node in target:
            return True
        if node not in seen:
            seen.add(node)
            pending.extend(edges.get(node, ()))
    return False


def test_notification_producers_and_their_callers_have_reviewed_rows_in_both_directions():
    data = inventory()
    for field in ("sites", "callers", "writers", "states", "registrations"):
        assert_exact(data[field], manifest(field))


def test_drift_guard_detects_an_addition_a_deletion_and_a_changed_contract():
    import pytest
    for actual, reviewed in (({"new": 1}, {}), ({}, {"stale": 1}), ({"event": 2}, {"event": 1})):
        with pytest.raises(AssertionError):
            assert_exact(actual, reviewed)


def test_reviewed_ast_spelling_preserves_populated_fields_and_required_none():
    tree = ast.parse("def send():\n    sink(None, targets=[])\n")
    assert reviewed_dump(tree) == (
        "Module(body=[FunctionDef(name='send', args=arguments(), body=[Expr(value=Call("
        "func=Name(id='sink', ctx=Load()), args=[Constant(value=None)], keywords=[keyword("
        "arg='targets', value=List(ctx=Load()))]))])])")
    original = reviewed_dump(tree)
    assert reviewed_dump(ast.parse("\n\ndef send():\n    sink(None, targets=[])\n")) == original
    assert reviewed_dump(ast.parse("def send():\n    sink(False, targets=[])\n")) != original
    assert reviewed_dump(ast.parse("def send():\n    sink(None, targets=[1])\n")) != original
    assert reviewed_dump(ast.parse("def send():\n    sink(None, private=[])\n")) != original
