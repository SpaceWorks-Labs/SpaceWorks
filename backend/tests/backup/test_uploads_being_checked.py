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
    assert lost_files.uploads_still_checked({"storage": facts}) == 1 and lost_files.uploads_still_checked({}) == 0


def test_the_space_backup_page_says_how_many_uploads_were_left_out():
    from django.template.loader import render_to_string

    item = {"archive": SimpleNamespace(completed_at=None, size_bytes=1, pk=1, get_trigger_display="Manual"),
            "scope": "space", "restorable": False, "files_missing": 0, "uploads_checked": 2}
    page = render_to_string("admin/backup/space_backup.html",
                            {"timeline": [item], "space": SimpleNamespace(pk=1, name="Lab")})
    assert "2 uploads were still being checked and are not in it." in page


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
    rows = {"events.SubmissionAsset": [{"id": "7", "state": "validating", "event_id": "2",
                                        "original_filename": "jane-doe.mp4"}],
            "events.StageFormAsset": [{"id": "3", "state": "uploaded", "event_id": "2", "assignment_id": "5",
                                       "response_id": "9", "original_filename": "sealed"},
                                      {"id": 4, "state": "ready", "event_id": 2, "original_filename": "sealed"}]}
    records = uploads_not_moved(SimpleNamespace(rows=lambda label: rows.get(label, [])))
    assert [(item["kind"], item["record"]) for item in records] == [("stage form file", 3), ("submission file", 7)]
    lines = list(report_lines({"uploads_not_moved": records}))
    assert "jane-doe" not in str(records) + str(lines)
    assert list(report_lines({"uploads_not_moved": records[:1]}))[-2].startswith("1 upload was still")
    assert records[1]["form"] is None
    assert "2 uploads" in lines[-3] and lines[-2] == "- stage form file 3, event 2, form 5, entry 9."


def test_a_cancelled_upload_arrives_settled_so_nothing_expects_its_file():
    from apps.evidence.models import EvidencePhoto
    from apps.tenant_migration.object_import import mark_never_uploaded
    from tests.backup.space_restore_helpers import seed_space
    from tests.encryption.conftest import enabled_encryption

    with enabled_encryption():
        member = make_user("arrives-member")
        space, _request = seed_space("arrives", member)
        photo = EvidencePhoto.objects.create(makerspace=space, evidence_type="issue", object_key="new/cancelled.jpg",
                                             uploaded_by=member)
        mark_never_uploaded(space, [{"bucket_kind": "private", "key": "old/cancelled.jpg"}],
                            {"old/cancelled.jpg": "new/cancelled.jpg"})
        photo.refresh_from_db()
        assert photo.object_retention_state.status == "unusable"
        assert photo.object_retention_state.last_error == "never_uploaded"
        assert lost_files._what_names("private", "new/cancelled.jpg") == ""  # no backup of the target counts it
