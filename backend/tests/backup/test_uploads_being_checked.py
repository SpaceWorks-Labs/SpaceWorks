"""Decision 2468: an upload still being checked stops no backup, is counted, makes a move wait, and ends."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.accounts.models import MemberSavedAsset
from apps.backup import lost_files, pending_uploads
from apps.backup.object_reference_retention import event_asset_projection
from apps.tenant_migration import preflight
from apps.tenant_migration.import_report_lines import report_lines
from apps.tenant_migration.reimbursement_assets_import import uploads_not_moved
from tests.backup.space_restore_helpers import make_user

pytestmark = pytest.mark.django_db


def test_a_submission_file_being_checked_never_stops_a_backup():
    facts = event_asset_projection({"state": "validating", "expired_at": None}, timezone.now())
    assert facts.capture is False


def test_a_backup_says_how_many_uploads_were_still_being_checked():
    member = make_user("checking-member")
    MemberSavedAsset.objects.create(user=member, object_key="read/cv.pdf", state="validating",
                                    staging_key="read/staging", verification_key="read/verify", size_bytes=1)
    facts = lost_files.account(SimpleNamespace(scope="platform", makerspace_id=None, pk=None), [], [])
    assert facts["uploads_still_checked"] == 1 == pending_uploads.count()
    assert lost_files.files_missing({"storage": facts}) == 0


class _Rows:
    def __init__(self, dates):
        self.dates = dates

    def filter(self, created_at__gte):
        return _Rows([date for date in self.dates if date >= created_at__gte])

    def count(self):
        return len(self.dates)


def test_a_move_waits_for_fresh_uploads_but_not_for_stuck_ones(monkeypatch):
    space = SimpleNamespace(pk=1)
    old = timezone.now() - timedelta(hours=25)
    monkeypatch.setattr(preflight, "being_checked", lambda _pk: [_Rows([old])])
    preflight._check_uploads_being_checked(space)
    monkeypatch.setattr(preflight, "being_checked", lambda _pk: [_Rows([old, timezone.now()])])
    with pytest.raises(preflight.SourcePreflightError, match="1 upload is still being checked"):
        preflight._check_uploads_being_checked(space)


def test_the_import_report_names_what_did_not_move():
    rows = {"events.SubmissionAsset": [{"id": 7, "state": "validating", "original_filename": "demo.mp4"}],
            "events.StageFormAsset": [{"id": 3, "state": "uploaded", "original_filename": "sealed"},
                                      {"id": 4, "state": "ready", "original_filename": "sealed"}]}
    names = uploads_not_moved(SimpleNamespace(rows=lambda label: rows.get(label, [])))
    assert names == ["StageFormAsset 3", "SubmissionAsset demo.mp4"]
    assert "demo.mp4" in list(report_lines({"uploads_not_moved": names}))[-1]
