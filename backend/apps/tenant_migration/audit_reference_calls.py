"""Which calls in a module write an audit entry, and which ones the drift guards cannot see (F15).

Plain syntax only: nothing here imports the scanned modules.
"""
import ast

RECORD_SOURCES = frozenset({
    "apps.audit.services",
    # Historical migration writer has the same action/meta positions and
    # must pass the same portable-reference and presentation drift checks.
    "apps.makerspaces.migration_support.fixed_roles_audit",
})
# The names the audit module goes by. A `.record` on one of them that no import explains is a hidden entry.
AUDIT_NAMES = frozenset({"audit", "audit_service", "services"})


def _source(node, package):
    if not node.level:
        return node.module
    if package is None:
        return None
    return ".".join([*package[:len(package) - node.level + 1], *([node.module] if node.module else [])])


def _audit_record_imports(tree, package=None):
    """``(names of the audit module, names of its record function)``; ``package`` resolves relative imports."""
    module_aliases, direct_names = set(), set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        source = _source(node, package)
        if source == "apps.audit":
            module_aliases.update(item.asname or item.name for item in node.names if item.name == "services")
        elif source in RECORD_SOURCES:
            direct_names.update(item.asname or item.name for item in node.names if item.name == "record")
    return module_aliases, direct_names


def _is_record_call(node, module_aliases, direct_names):
    if not isinstance(node, ast.Call):
        return False
    if isinstance(node.func, ast.Name):
        return node.func.id in direct_names
    return (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "record"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id in module_aliases
    )


def hidden_record_uses(tree, module_aliases, direct_names):
    """``(node, reason)``: an audit module from elsewhere (a parameter, another module) or record used as a value."""
    called = {id(node.func) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "record" and isinstance(node.value, ast.Name):
            name = node.value.id
            if name in module_aliases:
                if id(node) not in called and isinstance(node.ctx, ast.Load):
                    yield node, "record function used as a value"
            elif name in AUDIT_NAMES:
                yield node, "record on an audit module the guard cannot resolve"
        elif (isinstance(node, ast.Name) and node.id in direct_names and isinstance(node.ctx, ast.Load)
              and id(node) not in called):
            yield node, "record function used as a value"
