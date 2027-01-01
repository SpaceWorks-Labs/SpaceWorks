"""backend-B07-r8 F1, without a database: the old server warns before the copy of a moved space is deleted."""
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from apps.makerspaces import admin_lifecycle_actions, lifecycle
from apps.managed_hosting import purge_hold
from apps.space_controls.serializers import HealthCardSerializer
from apps.tenant_migration import aborted_import_purge, moved_out_notice

AT = datetime(2026, 12, 1, tzinfo=UTC)


@pytest.fixture
def handoff(monkeypatch):
    def put(row):
        asked = {}
        rows = SimpleNamespace(select_related=lambda *_names: SimpleNamespace(first=lambda: row))
        monkeypatch.setattr(moved_out_notice.MigratedOutHandoff, "objects",
                            SimpleNamespace(filter=lambda **filters: asked.update(filters) or rows))
        return asked
    return put


def test_a_moved_space_names_the_new_server_on_the_purge_page(monkeypatch, handoff):
    asked = handoff(SimpleNamespace(target_deployment_id="server-new", migrated_out_at=AT,
                                    pairing=SimpleNamespace(target_fingerprint="abc123")))
    monkeypatch.setattr(aborted_import_purge, "notice_lines", lambda _space: [])
    monkeypatch.setattr("apps.backup.offsite_retention.copies_out_of_reach", lambda _space: [])
    monkeypatch.setattr(lifecycle, "archive_impact", lambda _space: {})
    monkeypatch.setattr(purge_hold, "hold_lines", lambda _space: [])  # no hosting money is owed here
    space = SimpleNamespace(pk=3)
    [row] = admin_lifecycle_actions.visible_archive_impacts([space])
    text = " ".join(row["import_lines"])
    assert "server-new" in text and "abc123" in text and "only complete copy" in text
    assert asked == {"source_tenant": space, "state": "migrated_out", "reopened_at__isnull": True}
    told = moved_out_notice.moved_out(space)
    assert HealthCardSerializer().fields["moved_out"].to_representation(told)["server"] == "server-new"


def test_a_space_that_never_moved_has_no_notice(handoff):
    handoff(None)
    assert moved_out_notice.moved_out(SimpleNamespace(pk=3)) is None
    assert moved_out_notice.moved_out_lines(SimpleNamespace(pk=3)) == []
