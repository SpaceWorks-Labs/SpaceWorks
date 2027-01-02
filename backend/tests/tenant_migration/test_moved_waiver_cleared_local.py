"""Decision 2368 (backend-reds-2-r2 F1): no imported membership keeps a waiver acceptance, a linked person included. No database."""
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.tenant_migration.row_references import _clear_walk_in_waiver_evidence

FIELDS = ("waiver_accepted_at", "waiver_version_accepted", "accepted_waiver", "witnessed_waiver", "witnessed_waiver_version",
          "witnessed_by", "witnessed_actor_snapshot", "witnessed_at")
MEMBERSHIP = "makerspaces.MakerspaceMembership"


def _columns():
    model = apps.get_model(MEMBERSHIP)
    return [model._meta.get_field(name).column for name in FIELDS]


@pytest.mark.parametrize("resolution", ["link_existing", "create_walk_in"])
def test_every_imported_membership_arrives_without_a_waiver_acceptance(resolution, monkeypatch):
    # The decision is no longer asked: a linked person is cleared exactly like a walk-in.
    import apps.tenant_migration.identity_resolution as identity_resolution
    monkeypatch.setattr(identity_resolution, "decision_for_source_user",
                        lambda job, user_id: SimpleNamespace(identity_resolution=resolution))
    row = {column: "archived" for column in _columns()}
    row["user_id"] = 77
    _clear_walk_in_waiver_evidence(MEMBERSHIP, {"user_id": 12}, row, job=object())
    assert all(row[column] is None for column in _columns())
    assert row["user_id"] == 77


def test_other_rows_are_left_alone():
    row = {"accepted_waiver_id": 5}
    _clear_walk_in_waiver_evidence("events.EventRegistration", {"user_id": 12}, row, job=object())
    assert row == {"accepted_waiver_id": 5}
