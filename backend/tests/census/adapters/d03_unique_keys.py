"""Unique-key resolution for D03 closure certificates (CENSUS-D03-CLOSE).

Source-only: models are read from the census trees, never imported. A model name
that is defined more than once repo-wide, or whose bases cannot be followed, has
no keys, so the certificate that needs them fails closed.
"""
import ast
from functools import lru_cache

from tests.census.source_census_D03 import census, dotted

ONE_TO_ONE = {"OneToOneField"}


def kind_of(value):
    return dotted(value.func).rsplit(".", 1)[-1] if isinstance(value, ast.Call) else ""


def flag(call, name):
    return any(k.arg == name and isinstance(k.value, ast.Constant) and k.value.value is True
               for k in call.keywords)


def strings(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,)
    if isinstance(node, (ast.Tuple, ast.List)) and all(
            isinstance(n, ast.Constant) and isinstance(n.value, str) for n in node.elts):
        return tuple(n.value for n in node.elts)
    return None


def own_keys(cls):
    keys = []
    for node in cls.body:
        value = node.value if isinstance(node, (ast.Assign, ast.AnnAssign)) else None
        if not isinstance(value, ast.Call):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if isinstance(target, ast.Name) and (
                    flag(value, "unique") or flag(value, "primary_key") or kind_of(value) in ONE_TO_ONE):
                keys.append(frozenset({target.id}))
    for node in cls.body:
        if not (isinstance(node, ast.ClassDef) and node.name == "Meta"):
            continue
        for item in node.body:
            if not isinstance(item, ast.Assign) or not isinstance(item.targets[0], ast.Name):
                continue
            name = item.targets[0].id
            if name == "unique_together":
                elts = item.value.elts if isinstance(item.value, (ast.Tuple, ast.List)) else []
                groups = [item.value] if elts and all(isinstance(n, ast.Constant) for n in elts) else elts
                keys += [frozenset(strings(g)) for g in groups if strings(g)]
            elif name == "constraints" and isinstance(item.value, (ast.Tuple, ast.List)):
                for call in item.value.elts:
                    if kind_of(call) != "UniqueConstraint":
                        continue
                    options = {k.arg: k.value for k in call.keywords}
                    # A partial or expression constraint does not cover every row.
                    if "condition" in options or call.args or "fields" not in options:
                        continue
                    fields = strings(options["fields"])
                    if fields:
                        keys.append(frozenset(fields))
    return keys


@lru_cache(maxsize=1)
def model_index():
    classes = {}
    for path, tree in census()[0].items():
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                classes.setdefault(node.name, []).append((path, node))
    return classes


def keys_of(name, depth=0):
    """Unique key sets of the single repo model `name`, following repo base classes; None if unknown."""
    found = model_index().get(name, [])
    if len(found) != 1 or depth > 4:
        return None
    _, cls = found[0]
    keys = list(own_keys(cls))
    for base in cls.bases:
        parent = dotted(base).rsplit(".", 1)[-1]
        if parent in model_index():
            inherited = keys_of(parent, depth + 1)
            if inherited is None:
                return None
            keys += inherited
    return keys
