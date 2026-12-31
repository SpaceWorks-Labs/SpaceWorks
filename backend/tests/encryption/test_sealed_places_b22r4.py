"""backend-B22 r4 F2: every place that seals a space's value is a place key retirement and restores read."""
import ast
from pathlib import Path

from django.conf import settings

from apps.encryption.key_references import HISTORY_FIELDS, HISTORY_SEALED_FOR
from apps.encryption.registry import fields_for_label

APPS = Path(settings.BASE_DIR) / "apps"
SEALS = ("apps.encryption.crypto", "encrypt")
SEALS_SOURCE = ("apps.events.answer_derivations.crypto", "encrypt_source")
# Reviewed: each writes registered columns, or the birth-date history in HISTORY_FIELDS.
SEALING = {
    "apps.backup.space_restore_sealing",  # registered fields only (`fields_for_label`)
    "apps.encryption.maintenance_programme", "apps.encryption.mappers", "apps.encryption.rekey_rows",
    "apps.events.answer_derivations.crypto", "apps.events.certificates.preparation", "apps.events.submissions.pii",
    "apps.tenant_migration.credential_block",  # sealed for the transfer file, never stored in a space's row
    "apps.tenant_migration.pii_equipment_intent", "apps.tenant_migration.pii_equipment_use_intent",
    "apps.tenant_migration.pii_events_programme", "apps.tenant_migration.pii_reencryption",
    "apps.tenant_migration.pii_reimbursements",
}
SOURCE_SEALING = {
    "apps.backup.space_restore_sealing",  # registered fields only (`fields_for_label`)
    ("apps.events.answer_derivations.lifecycle", "reopen_reason_envelope"),
    ("apps.events.answer_derivations.portability", "field"),  # passes on the name of the value it remaps
    ("apps.events.answer_derivations.preparation", "source_dob_envelope"),
    ("apps.events.programme.form_lifecycle", "reopen_reason_envelope"),
}
ADVICE = (
    "A module seals values with a space's data key and is not reviewed (or a reviewed one is gone). Register the "
    "column in apps/encryption/registry.py, or, for JSON, add it to HISTORY_FIELDS and HISTORY_SEALED_FOR in "
    "apps/encryption/key_references.py. Otherwise a restore does not check it and its key can be retired. "
    "Then update this list."
)


def _absolute(node, package):
    if not node.level:
        return node.module or ""
    base = package.split(".")[:len(package.split(".")) - node.level + 1]
    return ".".join([*base, *([node.module] if node.module else [])])


def calls_of(source, module, target, package=None):
    """Calls of ``target`` (module, name) in ``source``: any alias, relative import or module attribute."""
    home, name = target
    tree, names, modules = ast.parse(source), set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            origin = _absolute(node, package or module.rpartition(".")[0])
            for item in node.names:
                if origin == home and item.name == name:
                    names.add(item.asname or item.name)
                if f"{origin}.{item.name}" == home:
                    modules.add(item.asname or item.name)
        elif isinstance(node, ast.Import):
            modules.update(item.asname or item.name for item in node.names if item.name == home)
    if module == home:
        names.add(name)
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call) and (
        isinstance(node.func, ast.Name) and node.func.id in names
        or isinstance(node.func, ast.Attribute) and node.func.attr == name and ast.unparse(node.func.value) in modules)]


def _calls(target):
    for path in sorted(APPS.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if target[1] not in source or "migrations" in path.parts:
            continue
        parts = path.relative_to(APPS.parent).with_suffix("").parts
        package = ".".join(parts[:-1])
        module = package if parts[-1] == "__init__" else ".".join(parts)
        for call in calls_of(source, module, target, package):
            yield module, call


def test_only_reviewed_modules_seal_a_value_with_a_spaces_key():
    assert {module for module, _call in _calls(SEALS)} == SEALING, ADVICE


def test_a_birth_date_value_is_sealed_only_for_a_name_a_restore_opens():
    found = set()
    for module, call in _calls(SEALS_SOURCE):
        given = next((item.value for item in call.keywords if item.arg == "field"), ast.Constant("source_dob_envelope"))
        found.add((module, given.value if isinstance(given, ast.Constant) else ast.unparse(given)))
    assert found == SOURCE_SEALING, ADVICE
    label = HISTORY_FIELDS[0][0]
    readable = {*(field.field_name for field in fields_for_label(label)), *HISTORY_SEALED_FOR.values()}
    assert {name for _module, name in found} - {"field"} <= readable, ADVICE


def test_the_search_sees_an_alias_a_relative_import_and_the_module_itself():
    for source, module in (
        ("from apps.encryption.crypto import encrypt as seal\nseal(b'')", "apps.new.thing"),
        ("from .crypto import encrypt\nencrypt(b'')", "apps.encryption.thing"),
        ("from ..encryption import crypto as c\nc.encrypt(b'')", "apps.new.thing"),
        ("import apps.encryption.crypto\napps.encryption.crypto.encrypt(b'')", "apps.new.thing"),
    ):
        assert len(calls_of(source, module, SEALS)) == 1, source
    assert not calls_of("from .mail_crypto import encrypt\nencrypt(b'')", "apps.new.thing", SEALS)
