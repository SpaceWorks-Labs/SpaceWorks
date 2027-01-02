"""An id in audit metadata is seen through a helper function and under any name (B08-r2 F3)."""
import pytest

from apps.data_export.reference_provenance import ReferenceProvenanceWriter
from apps.tenant_migration.audit_reference_guards import discover_audit_meta_references, validate_audit_meta_references
from apps.tenant_migration.audit_references import AUDIT_META_REFERENCES, AuditReferenceDisposition as D
from apps.tenant_migration.reference_guards import ReferenceRegistryError


@pytest.fixture(scope="module")
def discovered():
    return discover_audit_meta_references()


@pytest.mark.parametrize("edge", [
    ("machine.operator_assigned", "user_id"),  # through machines.services._audit
    ("event.hackathon.team_member_moved", "from_team_id"),  # through a helper that also completes the action's name
    ("event.website_delay_changed", "session_id"),  # through a helper with **meta
    ("event.order_attendees_updated", "seats"),  # a list of ids under a plain name
    ("public_tool.problem_reported", "quarantined[].product_id"),  # .values("id", "product_id", ...)
])
def test_the_scan_finds_ids_it_used_to_miss(discovered, edge):
    assert edge in discovered.id_paths
    assert edge in AUDIT_META_REFERENCES


HELPER = '''
from apps.audit import services as audit

def _audit(row, actor, action, meta=None):
    audit.record(actor, f"future.{action}", target=row, meta={**(meta or {}), "kind": row.kind})

def outer(row, actor, action, **details):
    _audit(row, actor, action, details)
'''


@pytest.mark.parametrize("call,path", [
    ('_audit(row, actor, "moved", {"chairs": [chair.pk for chair in chairs]})', "chairs"),
    ('outer(row, actor, "moved", table_id=table)', "table_id"),
    ('outer(row, actor, "moved", places=list(rows.values_list("id", flat=True)))', "places"),
])
def test_an_id_a_helper_writes_must_be_declared(tmp_path, call, path):
    (tmp_path / "helper.py").write_text(HELPER, encoding="utf-8")
    (tmp_path / "caller.py").write_text(f"from .helper import _audit, outer\n\ndef move(row, actor, chairs, rows, table):\n    {call}\n",
                                        encoding="utf-8")
    discovery = discover_audit_meta_references(tmp_path)
    assert ("future.moved", path) in discovery.id_paths
    with pytest.raises(ReferenceRegistryError, match=path):
        validate_audit_meta_references(discovery=discovery)


@pytest.mark.parametrize("value", [
    "len([row.pk for row in rows])", "row.pk == other.pk", "fingerprint(row.pk)", "names[row.pk]",
    '"old" if row.pk else "new"',
])
def test_a_value_that_only_uses_an_id_is_not_one(tmp_path, value):
    (tmp_path / "caller.py").write_text(
        "from apps.audit import services as audit\n"
        f'audit.record(actor, "future.counted", meta={{"what": {value}}})\n', encoding="utf-8")
    assert discover_audit_meta_references(tmp_path).id_paths == frozenset()


def test_a_number_that_cannot_be_mapped_leaves_as_a_source_number():
    writer = ReferenceProvenanceWriter.__new__(ReferenceProvenanceWriter)
    writer._audit_meta, writer._audit_disposition, writer._source_id_prefix = AUDIT_META_REFERENCES, D, "source:"
    writer._unavailable_meta_ids, writer._unresolved_key = {("events.EventOrderSeat", "7")}, "unresolved_source_id"
    assert writer._project_audit_meta("presence.display_players_changed", {"players": [3, 4]}) == {
        "players": ["source:3", "source:4"]}
    assert writer._project_audit_meta("machine.operator_assigned", {"user_id": 9}) == {"user_id": "source:9"}
    assert writer._project_audit_meta("event.order_attendees_updated", {"seats": [6, 7]}) == {
        "seats": [6, {"unresolved_source_id": 7}]}
