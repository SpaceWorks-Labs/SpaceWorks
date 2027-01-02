"""A backup that lacks files the storage had lost: kept apart from a complete one, shown, told once (decision 2459)."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.template.loader import render_to_string
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.backup import offsite_retention, operator_notice, storage
from apps.backup.models import BackupArchive, BackupDestination, BackupDestinationUpload
from apps.backup.retention import is_usable, replacements, superseded_archives
from apps.backup.serializers import BackupArchiveSerializer
from apps.backup.services import purge_expired_archives
from apps.makerspaces.models import Makerspace
from apps.operations import platform_checks, platform_signals

pytestmark = [pytest.mark.django_db, pytest.mark.area_backup]


@pytest.fixture(autouse=True)
def no_bytes(monkeypatch):
    for name in ("delete_archive", "delete_archive_prefix"):
        monkeypatch.setattr(storage, name, lambda _key: True)
    monkeypatch.setattr(storage, "stream_verify", lambda _key, **_expected: None)


def _archive(*, days, missing=0, space=None, trigger="nightly", **storage_facts):
    made = timezone.now() - timedelta(days=days)
    lost = [{"bucket_kind": "private", "key": f"k{n}", "reason": "not in the store"} for n in range(missing)]
    return BackupArchive.objects.create(
        scope="makerspace" if space else "deployment", makerspace=space, trigger=trigger, status="available",
        object_key=f"backup-archives/missing/{space and space.pk}-{days}-{missing}-{trigger}.tar.age",
        completed_at=made, expires_at=made + timedelta(days=7),
        manifest={"format": "test", **({"storage": {"not_captured": lost, **storage_facts}} if lost else {})})


@pytest.mark.parametrize("one_space", [False, True])
def test_the_newest_complete_backup_outlives_newer_ones_with_files_missing(one_space):
    space = Makerspace.objects.create(name="Kept", slug="missing-kept") if one_space else None
    _archive(days=60, space=space)
    complete = _archive(days=40, space=space)
    _archive(days=30, missing=2, space=space)
    newest = _archive(days=20, missing=2, space=space)
    assert purge_expired_archives() == 2
    assert set(BackupArchive.objects.values_list("pk", flat=True)) == {complete.pk, newest.pk}
    assert is_usable(complete) and list(replacements(complete)) == []
    _archive(days=0, space=space)  # the next complete one takes over
    assert purge_expired_archives() == 2


def test_a_safety_copy_with_files_missing_gives_way_to_any_real_backup():
    space = Makerspace.objects.create(name="Safety", slug="missing-safety")
    safety = _archive(days=10, missing=1, space=space, trigger="safety")
    real = _archive(days=20, missing=1, space=space)
    assert list(superseded_archives(BackupArchive.objects.all())) == [safety]
    assert list(replacements(safety)) == [real]


def _copy(destination, *, days, missing=0):
    made = timezone.now() - timedelta(days=days)
    archive = _archive(days=days, missing=missing)
    return BackupDestinationUpload.objects.create(
        destination=destination, archive=None, archive_id_snapshot=archive.pk, scope_snapshot="deployment",
        archive_completed_at_snapshot=made, files_missing_snapshot=missing, expected_size_bytes=1,
        expected_sha256="a" * 64, integrity_source="archive_row", remote_locator=f"copy/{archive.pk}",
        state="bytes_verified", verified_at=made, verified_size_bytes=1, next_attempt_at=made, expires_at=made)


def test_the_newest_complete_copy_stays_at_a_destination(monkeypatch):
    monkeypatch.setattr(offsite_retention.offsite_client, "destination_client", lambda _row: SimpleNamespace())
    monkeypatch.setattr(offsite_retention.offsite_client, "delete_remote", lambda *_args: None)
    destination = BackupDestination.objects.create(name="cold", endpoint_url="https://s3.test", bucket="b", region="r")
    _copy(destination, days=60)
    complete = _copy(destination, days=40)
    _copy(destination, days=30, missing=1)
    newest = _copy(destination, days=20, missing=1)
    assert offsite_retention.prune_offsite_copies() == 2
    left = BackupDestinationUpload.objects.filter(state="bytes_verified")
    assert set(left.values_list("pk", flat=True)) == {complete.pk, newest.pk}


def test_the_number_is_in_the_list_and_on_the_control_pages():
    complete, lacking = _archive(days=2), _archive(days=1, missing=3)
    assert [BackupArchiveSerializer(row).data["files_missing"] for row in (complete, lacking)] == [0, 3]
    for count, text in ((1, "Complete, 1 file missing"), (3, "Complete, 3 files missing")):
        page = render_to_string("admin/control/home_backups.html",
                                {"control_backups": {"ok": True, "platform_at": timezone.now(), "files_missing": count}})
        assert text in page


def test_the_dashboard_check_warns_but_does_not_fail():
    _archive(days=0, missing=2)
    data = {**platform_signals.backup_snapshot(), "automatic_enabled": True, "last_success_at": timezone.now(),
            "status": "complete", "has_error": False}
    assert data["files_missing"] == 2
    [row] = platform_checks.backup_check(data, timezone.now())
    assert row["status"] == "warn" and row["message"].endswith(": 2.")
    assert data["bucket_emptied"] is False
    [row] = platform_checks.backup_check({**data, "bucket_emptied": True}, timezone.now())
    assert row["status"] == "warn" and "wrong bucket name" in row["message"]
    [row] = platform_checks.backup_check({**data, "files_missing": 0}, timezone.now())
    assert row["status"] == "ok"
    [row] = platform_checks.backup_check({**data, "has_error": True}, timezone.now())
    assert row["status"] == "error"


def test_the_operator_is_told_once_and_again_only_when_more_files_are_missing(
        monkeypatch, django_capture_on_commit_callbacks):
    root = User.objects.create(username="missing-root", email="root@example.org", is_superuser=True, is_staff=True,
                               email_verified_at=timezone.now())
    monkeypatch.setattr("apps.operations.operator_alerts.recipients", lambda: [root])
    sent = []
    monkeypatch.setattr(operator_notice, "notify_superadmins",
                        lambda subject, text, **kwargs: sent.append((subject, text, kwargs)) or 1)

    def told(**kwargs):
        sent.clear()
        with django_capture_on_commit_callbacks(execute=True):
            operator_notice.notify_files_missing(_archive(**kwargs))
        return len(sent)

    space = Makerspace.objects.create(name="Told", slug="missing-told")
    assert told(days=9) == 0
    assert told(days=8, missing=1) == 1
    assert sent[0][0] == "Backup complete, 1 file missing" and sent[0][2]["emails"] == ["root@example.org"]
    assert told(days=7, missing=1) == 0
    assert told(days=7, missing=1, space=space) == 1 and "Told" in sent[0][1]  # each space counts for itself
    assert told(days=6, missing=3) == 1
    sent_before = sent[0][1]
    assert told(days=5, missing=2) == 0
    assert "wrong bucket name" not in sent_before
    assert told(days=4, missing=4, all_gone_buckets=["private"]) == 1 and "wrong bucket name" in sent[0][1]
    assert told(days=0, missing=9, space=space, trigger="extracted") == 0  # old data under today's date
    notes = AuditLog.objects.filter(action="backup.operator_notice_sent", meta__notice="files_missing")
    assert notes.count() == 4
