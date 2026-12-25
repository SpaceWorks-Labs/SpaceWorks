"""Lifecycle-exemption and object-mutation totality guards (split from `source_gate_guards`).

Re-exported from ``source_gate_guards``; import them from there.
"""

import ast

from .gate_policy import LIFECYCLE_EXEMPTIONS, OBJECT_MUTATION_PARTICIPANTS
from .source_gate_ast import (
    APPS_DIR,
    EntryPoint,
    all_functions as _all_functions,
    calls_gate as _calls_gate,
    held_by_boundary as _held_by_boundary,
    is_object_mutation as _is_object_mutation,
    is_storage_primitive as _is_storage_primitive,
    owner as _owner,
    parents as _parents,
    relative as _relative,
    storage_imports as _storage_imports,
    storage_parameters as _storage_parameters,
    trees as _trees,
)


class SourceGateCoverageError(AssertionError):
    pass


def validate_lifecycle_exemptions(apps_dir=APPS_DIR):
    actual = set()
    functions = _all_functions(apps_dir)
    for target in LIFECYCLE_EXEMPTIONS:
        if target not in functions:
            raise SourceGateCoverageError(f"stale lifecycle exemption: {target}")
        if _calls_gate(functions[target]):
            raise SourceGateCoverageError(
                f"lifecycle exemption unexpectedly participates: {target}"
            )
        actual.add(target)
    expected = {
        "apps.encryption.services.rotate_dek",
        "apps.encryption.services.disable_dek",
        "apps.encryption.services.rewrap_dek",
        "apps.makerspaces.lifecycle_archive.archive",
        "apps.makerspaces.lifecycle_archive._archive_locked",
        "apps.makerspaces.lifecycle_purge.purge",
    }
    _exact("lifecycle exemption", actual, expected)
    return frozenset(actual)


def _print_deletes(tree):
    """How this file spells ``print_storage.delete``: under the module's name or another, or imported by itself."""
    spelled = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for name in node.names:
                if name.name == "print_storage":
                    spelled.add(f"{name.asname or name.name}.delete")
                elif name.name == "delete" and (node.module or "").split(".")[-1] == "print_storage":
                    spelled.add(name.asname or name.name)
        elif isinstance(node, ast.Import):
            spelled |= {f"{name.asname or name.name}.delete" for name in node.names
                        if name.name.split(".")[-1] == "print_storage"}
        elif isinstance(node, ast.Attribute) and node.attr == "delete" and isinstance(node.value, ast.Attribute) \
                and node.value.attr == "print_storage":
            spelled.add(ast.unparse(node))
    return spelled


def discover_object_mutations(apps_dir=APPS_DIR):
    entries = []
    for path, module, tree in _trees(apps_dir):
        if _is_storage_primitive(module) or ".migrations." in f".{module}.":
            continue
        storage_aliases, direct_names = _storage_imports(tree)
        print_deletes = _print_deletes(tree)
        parents = _parents(tree)
        for call in (node for node in ast.walk(tree) if isinstance(node, ast.Call)):
            injected = _storage_parameters(call, parents)
            if not _is_object_mutation(call, storage_aliases | injected, direct_names):
                continue
            owner = _owner(call, parents)
            if owner is None:
                continue
            target, owner_node = owner
            full_target = f"{module}.{target}"
            # ``delete_keys`` and its wrapper ``print_storage.delete`` take every version away and are used between
            # two row steps, so nothing but a boundary around the call itself (or a declaration) counts for them
            # (aud-security r3 R5, r4 R4).
            removes_all = ((getattr(call.func, "id", None) or getattr(call.func, "attr", None)) == "delete_keys"
                           or ast.unparse(call.func) in print_deletes)
            participates = _held_by_boundary(call, parents) or not removes_all and (
                _calls_gate(owner_node)
                or "views" in path.stem
                or path.stem.startswith("admin")
                or path.stem == "tasks"
                or module.startswith("apps.backup.")
                or full_target in LIFECYCLE_EXEMPTIONS
            )
            entries.append(EntryPoint(
                full_target, _relative(path, apps_dir), call.lineno, participates,
            ))
    return tuple(sorted(entries))


def validate_object_mutation_coverage(
    apps_dir=APPS_DIR, *, participants=OBJECT_MUTATION_PARTICIPANTS
):
    entries = discover_object_mutations(apps_dir)
    actual = {entry.target for entry in entries}
    stale = set(participants) - actual
    if stale:
        raise SourceGateCoverageError(
            f"stale object-mutation participation: {sorted(stale)}"
        )
    missing = sorted({
        entry.target for entry in entries
        if not entry.participates
        and entry.target not in participants
    })
    if missing:
        raise SourceGateCoverageError(
            f"object mutations bypass source-gate participation: {missing}"
        )
    return entries


def _exact(kind, actual, declared):
    if actual != declared:
        raise SourceGateCoverageError(
            f"{kind} registry drifted; missing={sorted(actual - declared)}, "
            f"stale={sorted(declared - actual)}"
        )
