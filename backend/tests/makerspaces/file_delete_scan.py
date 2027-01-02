"""Finds every function under `apps/` that deletes stored files, for `test_every_file_delete_asks`."""
import ast
from pathlib import Path

import apps.makerspaces

APPS_DIR = Path(apps.makerspaces.__file__).resolve().parent.parent
# The functions that remove bytes, by name. `release_public_image_on_commit` is not here: what it schedules is, and
# that asks again under the space's lock.
DELETES = frozenset({
    "delete_all_versions", "delete_archive", "delete_archive_prefix", "delete_exact_key", "delete_keys", "delete_object", "delete_object_strict", "delete_objects",
    "delete_owned_prefix", "delete_public_image", "delete_quietly", "delete_receipt_keys", "delete_remote",
    "delete_report_object", "discard_staging_on_commit", "purge_object", "purge_upload", "release_public_image",
})
# Too common to stand alone: {name: how the module or object before it ends}.
AFTER_A_STORE = {"delete": ("storage", "store"), "release": ("website_assets",)}


def _bare_deletes(tree):
    """`delete` under the name it has here, when a file imports it from a storage module."""
    return {name.asname or name.name for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("storage")
            for name in node.names if name.name == "delete"}


def _names_a_delete(node, bare):
    if isinstance(node, ast.Name):
        return node.id in DELETES or node.id in bare
    if not isinstance(node, ast.Attribute):
        return False
    owner = getattr(node.value, "id", getattr(node.value, "attr", ""))
    return node.attr in DELETES or owner.endswith(AFTER_A_STORE.get(node.attr, ()))


def _calls(node):
    """The body of a function without the functions inside it, which are found by themselves."""
    for child in ast.iter_child_nodes(node):
        if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield child
            yield from _calls(child)


def deleting_functions(source):
    """{function: whether it asks `held_objects`} for every function here that deletes files."""
    tree, found = ast.parse(source), {}
    bare = _bare_deletes(tree)

    def visit(node, path):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{path}.{child.name}" if path else child.name
                if not isinstance(child, ast.ClassDef):
                    body = list(_calls(child))
                    if any(_names_a_delete(part, bare) for part in body):
                        found[name] = any(isinstance(part, ast.Call) and getattr(part.func, "id", "") == "held_objects"
                                          for part in body)
                visit(child, name)
            else:
                visit(child, path)

    visit(tree, "")
    return found


def every_delete():
    """{"app/file.py::function": asks} over the whole of `apps/`."""
    return {f"{path.relative_to(APPS_DIR).as_posix()}::{name}": asks
            for path in sorted(APPS_DIR.rglob("*.py")) if "migrations" not in path.parts
            for name, asks in deleting_functions(path.read_text(encoding="utf-8-sig")).items()}
