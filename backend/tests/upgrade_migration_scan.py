"""Which migrations since 0.9.3 could refuse data that is already there. Reads the files; needs no database."""
import ast
import re
from pathlib import Path

APPS = Path(__file__).resolve().parents[1] / "apps"
# The last migration number of each app in release 0.9.3 (tag v0.9.3-main.29). An app that is not here is new.
LEAVES_0_9_3 = {
    "accounts": 26, "admin_api": 1, "apiclients": 8, "audit": 9, "backup": 26, "bookings": 11, "boxes": 11,
    "data_export": 1, "devices": 4, "encryption": 7, "events": 25, "evidence": 7, "hardware_requests": 29,
    "integrations": 30, "inventory": 14, "machines": 26, "maintenance": 3, "makerspaces": 87,
    "notifications": 3, "operations": 13, "organizations": 3, "payments": 21, "presence": 2, "printing": 22,
    "procurement": 8, "roadmap": 1, "tenant_migration": 10, "warranty": 3,
}
DO_BLOCK = re.compile(r"DO\s+\$\w*\$")


def argument(call, name, position):
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return call.args[position] if len(call.args) > position else None


def text(node):
    return node.value if isinstance(node, ast.Constant) else None


def operations(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            yield getattr(node.func, "attr", getattr(node.func, "id", None)), node


def old_models(app, files):
    """Models that 0.9.3 already had: only their rows can be old."""
    names = set()
    for path in files:
        if int(path.name[:4]) <= LEAVES_0_9_3.get(app, 0):
            for op, call in operations(ast.parse(path.read_text(encoding="utf-8"))):
                if op == "CreateModel" and text(argument(call, "name", 0)):
                    names.add(text(argument(call, "name", 0)).lower())
    return names


def can_refuse(source, existing):
    """True when the migration tightens a rule on an old table, or has code that stops it."""
    tree = ast.parse(source)
    if any(isinstance(node, ast.Raise) for node in ast.walk(tree)) or "migration_support" in source:
        return True
    if "RAISE EXCEPTION" in source and DO_BLOCK.search(source):
        return True
    if re.search(r"CREATE UNIQUE|ADD CONSTRAINT|SET NOT NULL", source):
        return True
    for op, call in operations(tree):
        if op not in ("AddConstraint", "AlterUniqueTogether", "AlterField", "AddField"):
            continue
        model = text(argument(call, "model_name", 0) or argument(call, "name", 0))
        if model is not None and model.lower() not in existing:
            continue
        if op in ("AddConstraint", "AlterUniqueTogether"):
            return True
        field = argument(call, "field", 2)
        if isinstance(field, ast.Call) and any(k.arg == "unique" and text(k.value) for k in field.keywords):
            return True
    return False


def flagged_migrations():
    found = []
    for folder in sorted(APPS.glob("*/migrations")):
        app = folder.parent.name
        if app not in LEAVES_0_9_3:
            continue  # its tables do not exist on 0.9.3
        files = sorted(folder.glob("[0-9]*.py"))
        existing = old_models(app, files)
        found += [f"{app}.{path.stem}" for path in files
                  if int(path.name[:4]) > LEAVES_0_9_3[app]
                  and can_refuse(path.read_text(encoding="utf-8"), existing)]
    return found
