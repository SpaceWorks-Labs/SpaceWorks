"""F15: the audit drift guard reports every record call it cannot see, and reads relative imports."""
from apps.tenant_migration.audit_reference_guards import discover_audit_meta_references


def _discover(tmp_path, source):
    folder = tmp_path / "apps" / "bookings"
    folder.mkdir(parents=True)
    (folder / "sample.py").write_text(source, encoding="utf-8")
    return discover_audit_meta_references(tmp_path / "apps")


def test_a_record_call_on_a_handed_in_audit_module_is_reported(tmp_path):
    found = _discover(tmp_path, "def save(audit_service):\n    audit_service.record(None, 'booking.saved')\n")
    assert [item.reason for item in found.unresolvable] == ["record on an audit module the guard cannot resolve"]


def test_the_record_function_passed_on_as_a_value_is_reported(tmp_path):
    found = _discover(tmp_path, "from apps.audit.services import record\n\nWRITER = record\n")
    assert [item.reason for item in found.unresolvable] == ["record function used as a value"]


def test_a_relative_import_of_the_migration_writer_is_read(tmp_path):
    folder = tmp_path / "apps" / "makerspaces" / "migration_support"
    folder.mkdir(parents=True)
    (folder / "sample.py").write_text(
        "from .fixed_roles_audit import record\n\n"
        "record(1, 'staff.roles_migrated', 'x', 2, meta={'role_id': 2})\n", encoding="utf-8")
    found = discover_audit_meta_references(tmp_path / "apps")
    assert ("staff.roles_migrated", "role_id") in found.id_paths
    assert not found.unresolvable
