"""Decision 2445: an entry that a space move brought without its person's name says so, not "the system"."""
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.audit import services as audit
from apps.audit.admin import AuditLogAdmin
from apps.audit.imported import KEY
from apps.audit.models import AuditLog
from apps.audit.presentation import project
from apps.hardware_requests import timeline_service_audit as timeline
from apps.hardware_requests.serializers_timeline import TimelineEventSerializer
from apps.operations.reports_audit import build_audit_trail
from apps.tenant_migration.semantic_remap import remap_semantic_references
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db

NOT_CARRIED = "Name not carried over by the move"


def _imported(source_actor):
    """The row the import writes for a source entry whose actor column holds `source_actor`."""
    row = {"actor_id": None, "action": "makerspace.updated", "target_type": "", "target_id": "", "meta": {}}
    assert remap_semantic_references("audit.AuditLog", {**row, "actor_id": source_actor}, row, None,
                                     type("State", (), {"unresolved_audit_meta_ids": 0, "left_out": {}})())
    return row["meta"]


def test_the_import_marks_only_the_entries_that_had_a_person():
    assert _imported("41") == {KEY: True}
    assert _imported("") == {}


@pytest.fixture
def entries():
    space = make_space("moved-2445")
    manager = staff_account(space, "moved2445-manager", "space_manager")
    rows = {
        "imported": audit.record(None, "moved.imported", makerspace=space, meta=_imported("41")),
        "system": audit.record(None, "moved.system", makerspace=space),
        "normal": audit.record(manager, "moved.normal", makerspace=space),
    }
    return space, manager, rows


def test_the_activity_feed_and_audit_list_say_which_entry_lost_its_name(entries):
    space, manager, rows = entries
    client = authenticated_client(manager)
    for url in (reverse("admin-activity", args=[space.pk]), f"/api/v1/admin/audit-logs?makerspace={space.pk}"):
        found = {row["id"]: row for row in client.get(url).json()["results"]}
        assert [(found[rows[name].pk]["actor_not_carried"], found[rows[name].pk]["actor"] is None)
                for name in ("imported", "system", "normal")] == [(True, True), (False, True), (False, False)]
        assert found[rows["imported"].pk]["actor_display"] is None
    assert project(rows["imported"]).meta_redacted is project(rows["system"]).meta_redacted


def test_the_audit_trail_file_and_the_control_page_name_it_too(entries):
    space, manager, rows = entries
    printed = {row["action"]: row["actor"] for row in build_audit_trail(space.pk).records}

    assert printed["moved.imported"] == NOT_CARRIED
    assert printed["moved.system"] == ""
    assert printed["moved.normal"] == manager.username
    column = AuditLogAdmin(AuditLog, None).actor_name
    assert str(column(rows["imported"])) == NOT_CARRIED
    assert column(rows["system"]) is None and column(rows["normal"]) == manager


def test_the_request_history_says_it_too(entries, monkeypatch):
    _space, _manager, rows = entries
    monkeypatch.setattr(timeline, "request_audit_rows", lambda *_args: [rows["imported"], rows["system"]])
    events = timeline.audit_events(SimpleNamespace(pk=1), lambda *args: {"actor": args[2]})

    assert [(event["actor"], event["actor_not_carried"]) for event in events] == [(None, True), (None, False)]
    assert TimelineEventSerializer().fields["actor_not_carried"]
