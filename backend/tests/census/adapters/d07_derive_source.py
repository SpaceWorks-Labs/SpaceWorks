"""Source index for the D07 authority deriver: every repo module parsed once (stdlib AST only)."""
import ast
from functools import lru_cache
from pathlib import Path

APPS = Path(__file__).resolve().parents[3] / "apps"
VERBS = ("get", "post", "put", "patch", "delete")
GENERIC = {
    "ListAPIView": ("get",), "CreateAPIView": ("post",), "ListCreateAPIView": ("get", "post"),
    "RetrieveAPIView": ("get",), "UpdateAPIView": ("put", "patch"), "DestroyAPIView": ("delete",),
    "RetrieveUpdateAPIView": ("get", "put", "patch"), "RetrieveDestroyAPIView": ("get", "delete"),
    "RetrieveUpdateDestroyAPIView": ("get", "put", "patch", "delete"),
}
NEUTRAL_PERMISSIONS = {"IsActiveStaff", "IsAuthenticated", "AllowAny", "IsAuthenticatedOrReadOnly", "IsBrowserSession"}
BENIGN_CALLS = {"require_module", "require_module_locked", "require_module_for_servable", "require_feature",
                "require_membership_feature", "require_public_available", "require_public_surface",
                "require_recent_reauth", "require_full_session", "require_active_account", "require_person"}
MUTATIONS = {"save", "create", "delete", "update", "bulk_create", "bulk_update", "update_or_create", "get_or_create"}
AUTHORITY_WORDS = ("rbac", "authoriz", "is_space_manager", "effective_actions", "has_standing", "has_staff_standing", "can_")


def _name(node):
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None


def _is_403(body):
    # A function-local import before the refusal (`from ... import deny_local; deny_local(...)`, decision 733) is not a statement.
    for stmt in [s for s in body if not isinstance(s, (ast.Import, ast.ImportFrom))][:1]:
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call) and _name(stmt.value.func) == "deny_local":
            return True  # apps.admin_api.permissions.deny_local: 403 with standing, 404 without (593(1))
        if isinstance(stmt, ast.Raise) and stmt.exc is not None:
            exc = stmt.exc.func if isinstance(stmt.exc, ast.Call) else stmt.exc
            return _name(exc) == "PermissionDenied"
        if isinstance(stmt, ast.Return) and isinstance(stmt.value, ast.Call):
            return any(_name(kw.value) == "HTTP_403_FORBIDDEN" or getattr(kw.value, "value", None) == 403
                       for kw in stmt.value.keywords if kw.arg == "status")
    return False


def absolute_module(mod, is_package, node):
    """The dotted module a (possibly relative) `from x import y` names; None when it climbs out of the tree."""
    if node.level == 0:
        return node.module
    parts = mod.split(".") if is_package else mod.split(".")[:-1]
    keep = len(parts) - (node.level - 1)
    if keep < 1:
        return None
    return ".".join(parts[:keep] + ([node.module] if node.module else []))


def _index_key():
    """Cheap fingerprint of the apps tree: the cached index is reused only while no source file changed."""
    import hashlib
    digest = hashlib.sha1()
    for path in sorted(APPS.rglob("*.py")):
        stat = path.stat()
        digest.update(f"{path.relative_to(APPS.parent)}|{stat.st_size}|{stat.st_mtime_ns}".encode())
    return digest.hexdigest()


def _module_name(path):
    rel = path.relative_to(APPS.parent).with_suffix("")
    if "migrations" in rel.parts or "__pycache__" in rel.parts:
        return None, rel
    return ".".join(rel.parts[:-1] if rel.name == "__init__" else rel.parts), rel


class _LazyModules:
    """`source.modules[mod]` parses that file on first use; `mod in source.modules` needs no parse."""

    def __init__(self, src):
        self.src = src

    def __contains__(self, mod):
        return mod in self.src.paths

    def __getitem__(self, mod):
        return self.src.load(mod)


class _LazyClasses:
    def __init__(self, src):
        self.src = src

    def __contains__(self, key):
        return key in self.src.class_keys

    def __iter__(self):
        return iter(sorted(self.src.class_keys))

    def __getitem__(self, key):
        return self.src.load(key[0])["classes"][key[1]]

    def get(self, key, default=None):
        return self[key] if key in self else default


class Source:
    """The repo's classes, functions, imports and Action constants, parsed lazily (memory cap, decision 686).

    Pass 1 reads each file once, keeps only its module name, class names and package flag, and drops the AST; that small
    index is persisted as JSON in the temp directory and reused while no file changed. A module's AST is built on first
    use and at most `KEEP` of them stay resident: `trim()` (called between handler classes, never inside a scan, so node
    identities stay stable within one derivation) drops the rest.
    """

    KEEP = 60

    def __init__(self):
        import json
        import tempfile
        self.cache, self.resident = {}, {}
        cache_file = Path(tempfile.gettempdir()) / "spaceworks_d07_source_index.json"
        key, index = _index_key(), None
        try:
            stored = json.loads(cache_file.read_text(encoding="utf-8"))
            index = stored["index"] if stored.get("key") == key else None
        except (OSError, ValueError, KeyError):
            index = None
        if index is None:
            index = {}
            for path in sorted(APPS.rglob("*.py")):
                mod, rel = _module_name(path)
                if mod is None:
                    continue
                try:
                    tree = ast.parse(path.read_text(encoding="utf-8"))
                except (SyntaxError, UnicodeDecodeError):
                    continue
                index[mod] = {"path": str(path), "pkg": rel.name == "__init__",
                              "classes": [n.name for n in tree.body if isinstance(n, ast.ClassDef)]}
                del tree
            try:
                cache_file.write_text(json.dumps({"key": key, "index": index}), encoding="utf-8")
            except OSError:
                pass
        self.paths, self.class_keys, self.by_name, self.actions = index, set(), {}, {}
        for mod, row in sorted(index.items()):
            for name in row["classes"]:
                self.class_keys.add((mod, name))
                self.by_name.setdefault(name, []).append((mod, name))
        self.modules, self.classes = _LazyModules(self), _LazyClasses(self)
        action = self.classes[("apps.accounts.rbac_actions", "Action")]
        for node in action.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                self.actions[node.targets[0].id] = node.value.value

    def load(self, mod):
        info = self.resident.get(mod)
        if info is not None:
            return info
        row = self.paths[mod]
        tree = ast.parse(Path(row["path"]).read_text(encoding="utf-8"))
        info = {"tree": tree, "funcs": {}, "consts": {}, "imports": {}, "classes": {}, "pkg": row["pkg"]}
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                info["classes"][node.name] = node
            elif isinstance(node, ast.FunctionDef):
                info["funcs"][node.name] = node
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                info["consts"][node.targets[0].id] = node.value
            elif isinstance(node, ast.ImportFrom):
                target = absolute_module(mod, row["pkg"], node)
                for alias in node.names:
                    if target is not None:
                        info["imports"][alias.asname or alias.name] = (target, alias.name)
        self.resident[mod] = info
        return info

    def trim(self):
        """Drop resident ASTs once more than `KEEP` modules are held; call only between independent derivations."""
        if len(self.resident) > self.KEEP:
            self.resident.clear()

    def resolve_class(self, mod, name):
        if (mod, name) in self.classes:
            return mod, name
        target = self.modules[mod]["imports"].get(name)
        if target and (target[0], target[1]) in self.classes:
            return target[0], target[1]
        found = self.by_name.get(name, [])
        return found[0] if len(found) == 1 else None

    def resolve_func(self, mod, name, scope=None):
        for node in ast.walk(scope) if scope is not None else ():  # function-local `from x import name`
            if isinstance(node, ast.ImportFrom):
                target = absolute_module(mod, self.modules[mod]["pkg"], node)
                for alias in node.names:
                    if (alias.asname or alias.name) == name and target in self.modules                             and alias.name in self.modules[target]["funcs"]:
                        return target, self.modules[target]["funcs"][alias.name]
        if name in self.modules[mod]["funcs"]:
            return mod, self.modules[mod]["funcs"][name]
        target = self.modules[mod]["imports"].get(name)
        for _hop in range(3):  # follow a thin re-export barrel (`from .views_x import _helper`) to its definition
            if not target or target[0] not in self.modules:
                return None
            if target[1] in self.modules[target[0]]["funcs"]:
                return target[0], self.modules[target[0]]["funcs"][target[1]]
            target = self.modules[target[0]]["imports"].get(target[1])
        return None

    def resolve_module_func(self, mod, alias, attr, scope=None):
        """`alias.attr(...)` where `alias` is an imported repo module (module level or function-local import)."""
        pairs = [self.modules[mod]["imports"].get(alias)]
        for node in ast.walk(scope) if scope is not None else ():
            if isinstance(node, ast.ImportFrom):
                target = absolute_module(mod, self.modules[mod]["pkg"], node)
                pairs += [(target, a.name) for a in node.names if (a.asname or a.name) == alias and target]
        for pair in pairs:
            if pair is None:
                continue
            dotted = f"{pair[0]}.{pair[1]}"
            if dotted in self.modules and attr in self.modules[dotted]["funcs"]:
                return dotted, self.modules[dotted]["funcs"][attr]
        return None

    def action_of(self, mod, node):
        """Constant action string, or None. `Action.X`, `rbac.Action.X`, or a module constant of the same."""
        if isinstance(node, ast.Attribute):
            base = node.value
            if isinstance(base, ast.Name):
                origin = self.modules[mod]["imports"].get(base.id)
                if base.id == "Action" or origin in {("apps.accounts.rbac_actions", "Action"),
                                                       ("apps.accounts.rbac", "Action")}:
                    return self.actions.get(node.attr)
            elif isinstance(base, ast.Attribute) and base.attr == "Action":
                return self.actions.get(node.attr)
        if isinstance(node, ast.Name) and node.id in self.modules[mod]["consts"]:
            return self.action_of(mod, self.modules[mod]["consts"][node.id])
        return None

    def mro(self, key, seen=None):
        """Repo classes in method-resolution order (depth first, left to right), plus unresolved generic names."""
        seen = seen if seen is not None else set()
        if key in seen:
            return [], []
        seen.add(key)
        classes, generics = [key], []
        for base in self.classes[key].bases:
            name = _name(base)
            found = self.resolve_class(key[0], name) if name else None
            if found:
                more, gen = self.mro(found, seen)
                classes += more
                generics += gen
            elif name:
                generics.append(name)
        return classes, generics


@lru_cache(maxsize=1)
def source():
    return Source()
