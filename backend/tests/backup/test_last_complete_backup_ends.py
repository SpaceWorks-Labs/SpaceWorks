"""The last complete backup ends 90 days after its expiry, outside copies alike, also of a deleted space (decision 2467)."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.contrib import admin
from django.template.loader import render_to_string
from django.test import RequestFactory
from django.utils import timezone
from django.utils.formats import date_format

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.backup import last_complete_notice, offsite_retention, storage, tasks
from apps.backup.models import BackupArchive, BackupDestination, BackupDestinationUpload
from apps.backup.offsite_enqueue import eligible_archives
from apps.backup.retention import LAST_COMPLETE_DAYS, is_usable
from apps.backup.serializers import BackupArchiveSerializer
from apps.backup.serializers_offsite import BackupDestinationUploadSerializer
from apps.backup.services import purge_expired_archives
from apps.makerspaces import admin_lifecycle_actions
from apps.makerspaces.models import Makerspace
from apps.space_controls import health

pytestmark = [pytest.mark.django_db, pytest.mark.area_backup]
SECOND, DAY = timedelta(seconds=1), timedelta(days=1)
BORDER = pytest.mark.parametrize(("moment", "gone"), [(-SECOND, False), (timedelta(), True), (SECOND, True)],
                                 ids=["a second before", "at", "a second after"])


@pytest.fixture(autouse=True)
def no_bytes(monkeypatch):
    for name in ("delete_archive", "delete_archive_prefix"):
        monkeypatch.setattr(storage, name, lambda _key: True)
    monkeypatch.setattr(storage, "stream_verify", lambda _key, **_expected: None)
    monkeypatch.setattr(offsite_retention.offsite_client, "destination_client", lambda _row: SimpleNamespace())
    monkeypatch.setattr(offsite_retention.offsite_client, "delete_remote", lambda *_args: None)


@pytest.fixture
def at(monkeypatch):
    def move(moment):
        monkeypatch.setattr(timezone, "now", lambda: moment)
        monkeypatch.setattr("apps.audit.services.datetime", SimpleNamespace(now=lambda _zone: moment))
    return move


def _noticed(row, when, recipients=1):
    AuditLog.objects.create(action="backup.operator_notice_sent", target_type=row._meta.label_lower, target_id=str(row.pk),
                            meta={"notice": "last_complete_ending", "recipients": recipients}, created_at=when)


def _archive(made, *, expires, missing=0, space=None):
    lost = [{"bucket_kind": "private", "key": f"k{n}", "reason": "not in the store"} for n in range(missing)]
    return BackupArchive.objects.create(
        scope="makerspace" if space else "deployment", makerspace=space, trigger="nightly", status="available",
        object_key=f"backup-archives/last/{space and space.pk}-{made.timestamp()}.tar.age", completed_at=made,
        expires_at=expires, manifest={"format": "test", **({"storage": {"not_captured": lost}} if lost else {})})


def _copy(destination, made, *, expires, missing=0, space_id=None):
    return BackupDestinationUpload.objects.create(
        destination=destination, archive=None, archive_id_snapshot=_archive(made, expires=expires).pk,
        scope_snapshot="makerspace" if space_id else "deployment", makerspace_id_snapshot=space_id,
        archive_completed_at_snapshot=made, files_missing_snapshot=missing, expected_size_bytes=1,
        expected_sha256="a" * 64, integrity_source="archive_row", remote_locator=f"copy/{made.timestamp()}",
        state="bytes_verified", verified_at=made, verified_size_bytes=1, next_attempt_at=made, expires_at=expires)


def _destination(name="cold"):
    return BackupDestination.objects.create(name=name, endpoint_url="https://s3.test", bucket="b", region="r")


@BORDER
@pytest.mark.parametrize("one_space", [False, True])
def test_the_last_complete_backup_ends_ninety_days_after_its_expiry(at, moment, gone, one_space):
    space = Makerspace.objects.create(name="Ends", slug="last-ends") if one_space else None
    expires = timezone.now()
    complete = _archive(expires - 7 * DAY, expires=expires, space=space)
    later = _archive(expires, expires=expires + 400 * DAY, missing=2, space=space)
    assert LAST_COMPLETE_DAYS == 90
    _noticed(complete, expires + 75 * DAY)
    at(expires + 90 * DAY + moment)
    assert is_usable(complete) is not gone
    assert purge_expired_archives() == int(gone)
    assert list(BackupArchive.objects.order_by("completed_at")) == ([later] if gone else [complete, later])


def test_without_a_later_backup_the_last_one_stays(at):
    made = timezone.now()
    complete = _archive(made, expires=made + 7 * DAY)
    at(made + 1000 * DAY)
    assert purge_expired_archives() == 0 and is_usable(complete)


@BORDER
def test_the_last_complete_outside_copy_ends_alike(at, moment, gone):
    expires, cold = timezone.now(), _destination()
    complete = _copy(cold, expires - 30 * DAY, expires=expires)
    later = _copy(cold, expires, expires=expires + 400 * DAY, missing=1)
    _noticed(complete, expires + 75 * DAY)
    at(expires + 90 * DAY + moment)
    assert offsite_retention.prune_offsite_copies() == int(gone)
    complete.refresh_from_db()
    later.refresh_from_db()
    assert (complete.state, later.state) == ("deleted" if gone else "bytes_verified", "bytes_verified")


def _purged(at, moment, space_id):
    at(moment)
    AuditLog.objects.create(action="makerspace.purged", meta={"makerspace_id": space_id}, created_at=moment)


@BORDER
def test_every_outside_copy_of_a_deleted_space_ends_ninety_days_after_the_purge(at, moment, gone):
    purge, cold = timezone.now(), _destination()
    only = _copy(cold, purge - DAY, expires=purge + 3650 * DAY, space_id=987654)
    _purged(at, purge, 987654)
    assert offsite_retention.prune_offsite_copies() == 0
    at(purge + 90 * DAY + moment)
    assert offsite_retention.prune_offsite_copies() == int(gone)
    only.refresh_from_db()
    assert only.state == ("deleted" if gone else "bytes_verified") and only.expires_at == purge + 90 * DAY


@BORDER
def test_an_outside_copy_of_a_deleted_space_ends_earlier_with_its_own_retention(at, moment, gone):
    purge, cold = timezone.now(), _destination()
    only = _copy(cold, purge - DAY, expires=purge + 10 * DAY, space_id=987654)
    _purged(at, purge, 987654)
    at(purge + 10 * DAY + moment)
    assert offsite_retention.prune_offsite_copies() == int(gone)
    only.refresh_from_db()
    assert only.expires_at == purge + 10 * DAY


def test_a_deleted_space_without_a_purge_entry_is_counted_from_the_first_look(at):
    first, cold = timezone.now(), _destination()
    only = _copy(cold, first - DAY, expires=first + 3650 * DAY, space_id=987654)
    for day in (0, 30):
        at(first + day * DAY)
        offsite_retention.prune_offsite_copies()
        only.refresh_from_db()
        assert only.expires_at == first + 90 * DAY


def test_the_only_copy_of_a_living_space_or_the_server_stays(at):
    made, cold = timezone.now(), _destination()
    space = Makerspace.objects.create(name="Lives", slug="last-lives")
    _copy(cold, made, expires=made + DAY, space_id=space.pk)
    _copy(cold, made + SECOND, expires=made + DAY)
    at(made + 1000 * DAY)
    assert offsite_retention.prune_offsite_copies() == 0


def test_nothing_of_a_deleted_space_is_copied_any_more():
    now = timezone.now()
    gone = _archive(now - DAY, expires=now + DAY)
    BackupArchive.objects.filter(pk=gone.pk).update(scope="makerspace")
    kept = _archive(now, expires=now + DAY)
    assert list(eligible_archives(now)) == [kept]


@pytest.fixture
def mails(monkeypatch):
    root = User.objects.create(username="last-root", email="root@example.org", is_superuser=True, is_staff=True,
                               email_verified_at=timezone.now())
    monkeypatch.setattr("apps.operations.operator_alerts.recipients", lambda: [root])
    sent = []
    monkeypatch.setattr(last_complete_notice, "notify_superadmins",
                        lambda subject, text, **kwargs: sent.append((subject, text, kwargs)) or 1)
    return sent


@pytest.mark.parametrize(("moment", "told"), [(-SECOND, 0), (timedelta(), 1), (SECOND, 1), (15 * DAY, 1)])
@pytest.mark.parametrize("outside", [False, True])
def test_one_mail_at_least_fourteen_days_before_the_end(at, mails, moment, told, outside):
    expires = timezone.now()
    made = ((_destination(),) if outside else ())
    make = _copy if outside else _archive
    make(*made, expires - 7 * DAY, expires=expires)
    make(*made, expires, expires=expires + 400 * DAY, missing=3)
    if outside:
        BackupArchive.objects.all().delete()
    at(expires + 75 * DAY + moment)
    assert last_complete_notice.notify_ending() == told
    assert last_complete_notice.notify_ending() == 0  # once
    assert len(mails) == told
    if told:
        subject, text, kwargs = mails[0]
        assert subject.startswith("The last complete backup ends on ") and "Later ones lack 3 files." in text
        assert "the whole server" in text and ("at cold" in text) is outside
        assert kwargs == {"event": "backup_last_complete_ending", "emails": ["root@example.org"]}


@BORDER
@pytest.mark.parametrize("outside", [False, True])
def test_after_two_hundred_days_without_a_backup_the_warning_comes_first(at, mails, moment, gone, outside):
    """The first run after the pause lacks files: the last complete one stays 14 more days, counted from the mail."""
    expires, where = timezone.now(), (_destination(),) if outside else ()
    make = _copy if outside else _archive
    last = make(*where, expires - 7 * DAY, expires=expires)
    run = expires + 200 * DAY
    at(run)
    assert tasks.purge_expired_backup_archives_task.run() == 0 and not mails  # nothing newer: nothing ends
    make(*where, run, expires=run + 400 * DAY, missing=2)
    if outside:
        BackupArchive.objects.all().delete()

    def clean_up():
        return tasks.purge_expired_backup_archives_task.run() + offsite_retention.prune_offsite_copies()

    assert offsite_retention.prune_offsite_copies() == 0  # the outside clean-up runs before the daily mail, too
    assert clean_up() == 0 and len(mails) == 1
    assert date_format(timezone.localtime(run + 14 * DAY), "DATE_FORMAT") in mails[0][1]
    serializer = BackupDestinationUploadSerializer if outside else BackupArchiveSerializer
    assert serializer(last).data["last_complete_until"] == run + 14 * DAY
    at(run + 14 * DAY + moment)
    assert clean_up() == int(gone) and len(mails) == 1


@pytest.mark.parametrize("broken", [lambda *_args, **_kwargs: 0, lambda *_args, **_kwargs: 1 / 0])
def test_a_mail_nobody_got_is_recorded_tried_again_and_keeps_nothing_for_good(at, mails, monkeypatch, broken):
    expires = timezone.now()
    _archive(expires - 7 * DAY, expires=expires)
    _archive(expires, expires=expires + 400 * DAY, missing=1)
    monkeypatch.setattr(last_complete_notice, "notify_superadmins", broken)
    run = expires + 200 * DAY
    for day in (0, 1, 13):
        at(run + day * DAY)
        assert tasks.purge_expired_backup_archives_task.run() == 0
    entry = AuditLog.objects.get(action="backup.operator_notice_sent")  # one entry for all tries
    assert entry.meta["recipients"] == 0 and entry.created_at == run
    monkeypatch.setattr(last_complete_notice, "notify_superadmins", lambda *_args, **_kwargs: 1)
    assert last_complete_notice.notify_ending() == 1 and last_complete_notice.notify_ending() == 0
    at(run + 14 * DAY)  # counted from the first try, not from the late success
    assert tasks.purge_expired_backup_archives_task.run() == 1


def test_a_broken_notice_never_stops_the_clean_up(monkeypatch):
    now = timezone.now()
    _archive(now - 9 * DAY, expires=now - DAY)
    _archive(now, expires=now + DAY)
    monkeypatch.setattr(last_complete_notice, "notify_ending", lambda: 1 / 0)
    assert tasks.purge_expired_backup_archives_task.run() == 1


def test_the_lists_show_the_end_of_the_last_complete_one_only():
    now, cold = timezone.now(), _destination()
    older, last = _archive(now - 3 * DAY, expires=now), _archive(now - 2 * DAY, expires=now)
    lacking = _archive(now - DAY, expires=now, missing=1)
    rows = BackupArchiveSerializer([older, last, lacking], many=True).data
    assert [row["last_complete_until"] for row in rows] == [None, now + 90 * DAY, None]
    copies = [_copy(cold, now - 30 * DAY + n * DAY, expires=now, missing=missing) for n, missing in enumerate((0, 0, 2))]
    rows = BackupDestinationUploadSerializer(copies, many=True).data
    assert [row["last_complete_until"] for row in rows] == [None, now + 90 * DAY, None]
    for model, shown in ((BackupArchive, last), (BackupDestinationUpload, copies[1])):
        page = admin.site._registry[model]
        assert {"files_missing", "last_complete_kept_until"} <= set(page.list_display)
        marked = {row.pk: page.last_complete_kept_until(row) for row in page.get_queryset(RequestFactory().get("/"))}
        assert {pk: until for pk, until in marked.items() if until} == {shown.pk: now + 90 * DAY}


def test_the_purge_pages_count_only_the_copies_at_a_retired_destination():
    """The app has no access there any more, so the promised 90 days cannot hold for them (E3)."""
    now = timezone.now()
    space, other = (Makerspace.objects.create(name=name, slug=name.lower()) for name in ("Lab", "Other"))
    cold, old = _destination(), _destination("old")
    for shift, destination in ((timedelta(), cold), (SECOND, old)):
        for days in (3, 2, 1):
            _copy(destination, now - days * DAY + shift, expires=now, space_id=space.pk)
        _copy(destination, now + shift, expires=now, space_id=other.pk)
        _copy(destination, space.created_at - DAY + shift, expires=now)  # the whole server, before the space was there
        _copy(destination, space.created_at + DAY + shift, expires=now)  # the whole server, with its data
    gone, waiting, retired = BackupDestinationUpload.objects.filter(
        destination=old, makerspace_id_snapshot=space.pk).order_by("archive_completed_at_snapshot")
    BackupDestinationUpload.objects.exclude(pk=waiting.pk).update(uploaded_at=now)
    BackupDestinationUpload.objects.filter(pk=gone.pk).update(state="deleted")
    BackupDestinationUpload.objects.filter(pk=retired.pk).update(state="abandoned", last_error_code="destination_retired")
    assert offsite_retention.copies_out_of_reach(space) == []
    BackupDestination.objects.filter(pk=old.pk).update(retired_at=now)
    assert offsite_retention.copies_out_of_reach(space) == [{"copies": 2, "destination_name": old.name}]
    BackupDestinationUpload.objects.filter(pk=waiting.pk).update(uploaded_at=now)
    page = render_to_string("admin/makerspaces/purge_confirmation.html", {
        "impacts": admin_lifecycle_actions.visible_archive_impacts([space])})
    assert f"3 copies lie at a destination that is no longer connected: {old.name}. The app cannot delete them." in page
    assert health.card(space)["backups"]["copies_out_of_reach"] == [{"copies": 3, "destination_name": old.name}]
