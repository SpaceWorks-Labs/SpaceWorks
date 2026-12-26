"""For tests of a move's own lifecycle: the server-readiness check answers yes (decision 2399).

What that check refuses is tested in ``test_server_can_move_2399.py``.
"""
import pytest

STARTS = (
    "selfhost_move.check_server_can_move", "selfhost_move.run_source_preflight",
    "services_export_job.run_source_preflight", "views_admission_export.check_server_can_move",
    "tenant_dump_capture.check_server_can_move",
)


@pytest.fixture
def source_ready(monkeypatch):
    for name in STARTS:
        monkeypatch.setattr(f"apps.tenant_migration.{name}", lambda _space: None)
