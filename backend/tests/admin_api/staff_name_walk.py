"""Finds every place in the code that reads the name of somebody who acted (sensitive-routes L3, decision 2375).

It reads the source, so it needs no database. A place is a function, or the fields of a class, that
* reads a name of an account (`username`, `display_name`, a full name, a serializer `source`, a naming helper), and
* names a relation to who did something: `actor`, `created_by`, `issued_by`, `reviewer` and the like (`ACTED`).
Left out are the files no staff member reads through the API: migrations, commands, the operator admin, and the export
and restore code. Not seen: a name taken from a variable whose relation is only named in another function.
"""
import ast
import re
from pathlib import Path

APPS = Path(__file__).resolve().parents[2] / "apps"
SKIPPED_FOLDERS = {"migrations", "management", "tenant_migration", "data_export", "backup", "separability"}
NAMES = {"username", "display_name", "get_full_name", "get_username"}
HELPERS = {"user_name", "display_name_for_user", "public_display_name_for_user", "account_name_label", "actor_label",
           "owner_label", "_name", "_person_name", "person_name"}
SOURCE = re.compile(r"[a-z_.]*\.(username|display_name|get_full_name|get_username)")
VALUES = re.compile(r"[a-z_]*__(username|display_name)")
ACTED = re.compile(r"(?:.*[._])?(?:\w+_by|actor|reviewer|instructor|assignee|operator|owner|author|recorder|uploader|reporter)"
                   r"(?:_id)?(?:[._].*)?")
ASKS = {"colleague_names", "Colleagues", "knower", "namer", "on_page", "staff_name", "lending_person", "hide_colleagues",
        "known_actors", "known_actor_q"}
#: Addresses, not people: the parts of a parsed URL, a stored credential.
NOT_PEOPLE = {"parts", "parsed", "parsed_url", "url", "decoded_url", "player", "credentials"}


def _receiver(node):
    while isinstance(node, (ast.Attribute, ast.Call)):
        node = node.func if isinstance(node, ast.Call) else node.value
    return getattr(node, "id", "")


def _is_name(node):
    if isinstance(node, ast.Attribute):
        return node.attr in NAMES and isinstance(node.ctx, ast.Load) and _receiver(node.value) not in NOT_PEOPLE
    if isinstance(node, ast.Call):
        called = node.func
        if getattr(called, "id", getattr(called, "attr", "")) in HELPERS:
            return True
        return any(word.arg == "source" and isinstance(word.value, ast.Constant)
                   and SOURCE.fullmatch(str(word.value.value)) for word in node.keywords) or (
            getattr(called, "attr", "") in {"values", "values_list"}
            and any(isinstance(arg, ast.Constant) and VALUES.fullmatch(str(arg.value)) for arg in node.args))
    if isinstance(node, ast.ClassDef) and node.name == "Meta":  # a ModelSerializer that lists the column itself
        return any(isinstance(row, ast.Assign) and getattr(row.targets[0], "id", "") == "fields"
                   and any(isinstance(item, ast.Constant) and item.value in ("username", "display_name")
                           for item in ast.walk(row.value)) for row in node.body)
    return False


def _tells_who_acted(node):
    for item in ast.walk(node):
        text = item.attr if isinstance(item, ast.Attribute) else item.value if isinstance(item, ast.Constant) else ""
        if isinstance(text, str) and text.isascii() and " " not in text and text != "order_by" and ACTED.fullmatch(text):
            return True
    return False


def places(source):
    """`{qualified name: does it ask whom the reader may know}` for each function or class that reads a name."""
    found = {}

    def walk(node, inside, asks, acted):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name != "Meta":
            inside = (*inside, node.name)
            own = [row for row in node.body if not isinstance(row, (ast.FunctionDef, ast.ClassDef))] \
                if isinstance(node, ast.ClassDef) else [node]
            acted = any(_tells_who_acted(row) for row in own)
            if not isinstance(node, ast.ClassDef):  # a class that asks in one method proves nothing about another
                asks = asks or any(getattr(item, "id", getattr(item, "attr", None)) in ASKS for item in ast.walk(node))
        if acted and _is_name(node):
            found[".".join(inside) or "<module>"] = asks
        for child in ast.iter_child_nodes(node):
            walk(child, inside, asks, acted)

    walk(ast.parse(source), (), False, False)
    return found


def walk_apps():
    """`{"app/file.py::qualified.name": asks}` over the whole code."""
    result = {}
    for path in sorted(APPS.rglob("*.py")):
        relative = path.relative_to(APPS)
        if SKIPPED_FOLDERS & set(relative.parts) or relative.name.startswith("admin") and relative.name != "admin_loans.py":
            continue
        for name, asks in places(path.read_text(encoding="utf-8-sig")).items():
            result[f"{relative.as_posix()}::{name}"] = asks
    return result
