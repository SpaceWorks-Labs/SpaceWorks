"""Regressions for platform announcement mail and space controls."""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import StaffInvitation
from apps.integrations.models import EmailLog
from apps.makerspaces.models import Makerspace
from apps.makerspaces.module_install import ModuleInstallError
from apps.makerspaces.module_registry import default_enabled_module_keys
from apps.space_controls import schedule_mail, tasks
from apps.space_controls.held_mail import release_held_mail
from apps.space_controls.models import PlatformAnnouncement, SpaceControlState
from tests.hosting_requests.helpers import public_row

from .helpers import api, space, superadmin
from .test_announcements import BASE, announce, world  # noqa: F401

pytestmark = pytest.mark.django_db
HEALTH = "/api/v1/admin/platform/space-health"


def test_announcement_with_past_end_and_default_start_returns_field_error():
    response = api(superadmin()).post(
        BASE, {"title": "Notice", "body": "Text", "ends_at": "2020-01-01T00:00:00Z"}, format="json")
    assert (response.status_code, response.data["ends_at"].code) == (400, "invalid")
    assert not PlatformAnnouncement.objects.exists()


@pytest.mark.usefixtures("managed")
def test_hosting_approval_continues_when_email_install_is_refused(monkeypatch):
    from apps.makerspaces import module_install

    # Test spaces start with every module; a hosted space starts with the real opt-in set, without Email.
    modules = Makerspace._meta.get_field("enabled_modules")
    monkeypatch.setattr(modules, "default", default_enabled_module_keys)
    monkeypatch.delitem(modules.__dict__, "_get_default", raising=False)
    row, _ = public_row()
    install = module_install.install_module

    def install_module(makerspace, key, actor):
        if key == "email":
            raise ModuleInstallError("This edition does not ship email.")
        return install(makerspace, key, actor)

    monkeypatch.setattr(module_install, "install_module", install_module)
    response = api(superadmin()).post(f"/api/v1/admin/platform/hosting-requests/{row.pk}/approve", {}, format="json")
    assert (response.status_code, response.data["invitation"]) == (200, "unavailable")
    row.refresh_from_db()
    assert row.status == "accepted"
    assert not StaffInvitation.objects.filter(makerspace=row.created_makerspace).exists()


def test_health_filter_finds_archived_space_after_the_first_500_names():
    Makerspace.objects.bulk_create(
        [Makerspace(name=f"A Space {n:03d}", slug=f"health-filter-{n}") for n in range(501)])
    archived = space("z-archived", archived_at=timezone.now())
    client = api(superadmin())
    response = client.get(HEALTH, {"state": "archived"})
    assert response.status_code == 200
    assert [(row["id"], row["state"]) for row in response.data["results"]] == [(archived.pk, "archived")]
    response = client.get(HEALTH, {"state": "invented"})
    assert (response.status_code, response.data["state"].code) == (400, "invalid")


def test_held_mail_enqueues_past_the_first_batch_and_continues_after_one_failure(
    monkeypatch, django_capture_on_commit_callbacks,
):
    lab = space()
    rows = EmailLog.objects.bulk_create([EmailLog(
        makerspace=lab, to_email="reader@example.test", subject="Reminder", text_body="Body",
        stream="hardware", event="return_reminder", status=EmailLog.Status.PENDING, email_retryable=True,
    ) for _ in range(5001)])
    queued = []

    def enqueue(pk):
        if pk == rows[0].pk:
            raise RuntimeError("broker rejected this row")
        queued.append(pk)

    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", enqueue)
    with django_capture_on_commit_callbacks(execute=True):
        assert release_held_mail(lab.pk) == 5001
    assert queued == [row.pk for row in rows[1:]]


def test_schedule_scans_past_already_reminded_spaces(monkeypatch):
    monkeypatch.setattr(tasks, "BATCH", 1)
    now = timezone.now()
    for n in range(5):
        lab = space(f"schedule-{n}")
        SpaceControlState.objects.update_or_create(makerspace=lab, defaults={
            "archive_on": now + timedelta(hours=20),
            "reminders_sent": ["archive:7", "archive:1"] if n < 4 else [],
        })
    recipients = []
    monkeypatch.setattr(schedule_mail, "schedule_manager_mail", lambda pk, **kwargs: recipients.append(pk))
    assert tasks.run_schedules(now)["reminded"] == 1
    assert recipients == [lab.pk]


def test_announcement_target_queries_stay_flat_across_list_rows(world):
    announce(world, audience="selected_spaces", makerspace_ids=[world.north.pk])
    client = api(world.root)
    with CaptureQueriesContext(connection) as few:
        first = client.get(BASE)
    for n in range(10):
        announce(world, title=f"Notice {n}", audience="selected_spaces", makerspace_ids=[world.north.pk, world.south.pk])
    with CaptureQueriesContext(connection) as many:
        later = client.get(BASE)
    assert first.status_code == later.status_code == 200
    assert len(later.data["results"]) == 11
    assert len(many) == len(few)
