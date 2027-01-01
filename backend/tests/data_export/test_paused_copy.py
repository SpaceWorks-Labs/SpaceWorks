"""aud-security-3-r7 (decision 2365): a person of a paused space gets the file the operator prepared, and nothing else."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as Row
from unittest import mock
from uuid import UUID

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import User
from apps.admin_api import views_member_privacy_requests as staff_views
from apps.data_export import paused_download, subject_tasks, subject_views
from apps.data_export.models import DataExportJob
from apps.makerspaces import servability
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.space_controls import personal_rights, write_policy
from apps.space_controls.errors import SpaceReadOnly, SpaceSuspended
from apps.space_controls.models import SpaceControlState
from apps.tenant_migration import middleware
from tests.data_export.test_subject_access import client_for, subject_setup, url  # noqa: F401
from tests.space_controls.test_machine_stops_s02b import STATES, space_in, through_the_gate
from tests.stage4.helpers import bearer_client

JOB = UUID(int=5)
PAUSED, ACTIVE = Makerspace.LifecycleState.SUSPENDED, Makerspace.LifecycleState.ACTIVE
OTHERS = ["member-subject-export-list", "member-subject-export-detail", "member-saved-details-export-create"]


@pytest.fixture
def ask(monkeypatch):
    """The three real views for one signed-in person; only the look-ups are answered here."""
    person = User(pk=3, username="ada", is_active=True)

    def run(view, *, state, prepared=True, method="post", member=True, **kwargs):
        space = Row(pk=1, lifecycle_state=state)
        job = Row(pk=JOB)
        monkeypatch.setattr(subject_views, "own_data_membership", lambda *_: Row(makerspace=space) if member else None)
        monkeypatch.setattr(subject_views, "require_module", lambda *_: None)
        monkeypatch.setattr(subject_views, "own_jobs", mock.MagicMock())
        monkeypatch.setattr(subject_views, "visible_own_jobs", lambda *_: "own jobs")
        monkeypatch.setattr(subject_views, "get_object_or_404", lambda rows, pk: job)
        monkeypatch.setattr(subject_views, "signed_download", lambda found, user: {
            "url": "https://files.example.test/one.zip", "expires_at": timezone.now()})
        files = mock.MagicMock()
        files.return_value.filter.return_value.exists.return_value = prepared
        monkeypatch.setattr(paused_download, "operator_files", files)
        request = getattr(APIRequestFactory(), method)("/x", {}, format="json")
        force_authenticate(request, person)
        response = view.as_view()(request, makerspace_id=1, **kwargs)
        return response, files
    return run


def test_the_person_downloads_the_file_the_operator_prepared(ask):
    response, files = ask(subject_views.SubjectExportDownloadView, state=PAUSED, job_id=JOB)
    assert response.status_code == 200 and response.data["url"].endswith("one.zip")
    asked = files.return_value.filter.call_args.kwargs
    assert (asked["pk"], asked["makerspace_id"], asked["requested_by"].pk) == (JOB, 1, 3)


def test_every_other_file_and_every_other_view_stays_refused(ask):
    with pytest.raises(SpaceSuspended):
        ask(subject_views.SubjectExportDownloadView, state=PAUSED, prepared=False, job_id=JOB)
    with pytest.raises(SpaceSuspended):
        ask(subject_views.SubjectExportListView, state=PAUSED, method="get")
    with pytest.raises(SpaceSuspended):
        ask(subject_views.SubjectExportListView, state=PAUSED)


def test_a_stranger_learns_nothing_and_an_open_space_asks_nothing_new(ask):
    assert ask(subject_views.SubjectExportDownloadView, state=PAUSED, member=False, job_id=JOB)[0].status_code == 404
    response, files = ask(subject_views.SubjectExportDownloadView, state=ACTIVE, prepared=False, job_id=JOB)
    assert response.status_code == 200 and not files.called


def test_the_gate_opens_the_download_and_nothing_else(monkeypatch):
    with space_in(STATES["paused"][0]):
        reached, states = through_the_gate(monkeypatch, "member-subject-export-download", {})
        assert reached and states == (servability.ACTIVE, servability.SUSPENDED)
        assert [through_the_gate(monkeypatch, name, {})[0] for name in OTHERS] == [False] * len(OTHERS)
        with personal_rights.http_context(Row(method="GET"), "member-subject-export-download"):
            assert servability.servable_states() == (servability.ACTIVE,)


def test_the_operators_files_are_those_made_during_the_pause():
    sql = str(paused_download.operator_files().query)
    assert '"prepared_by_staff"' in sql and '"archived_at" IS NULL' in sql and "suspended" in sql
    assert '"created_at" >= ("space_controls_spacecontrolstate"."suspended_at")' in sql


@pytest.mark.parametrize(("source", "contact"), [("# Imprint\n\nmail@example.test", True), ("", False)])
def test_a_refused_member_reads_whom_to_ask(monkeypatch, source, contact):
    monkeypatch.setattr("apps.operations.legal_pages.resolve", lambda slug, **_more: {"markdown": source})
    told = middleware._lock_payload(SpaceSuspended(), "member-payments")
    assert told["code"] == "space_suspended" and "copy of your data. Ask the operator of this platform" in told["detail"]
    assert ("imprint" in told["detail"]) is contact
    for exc, name in ((SpaceSuspended(), "admin-inventory"), (SpaceSuspended(), None), (SpaceReadOnly(), "member-payments")):
        assert middleware._lock_payload(exc, name)["detail"] == str(exc)


def test_the_operator_gets_the_link_only_for_a_finished_file_of_a_paused_space(monkeypatch, settings):
    settings.PUBLIC_APP_BASE_URL = "https://makers.example.test/"
    files = mock.MagicMock()
    monkeypatch.setattr(paused_download, "operator_files", files)
    monkeypatch.setattr(staff_views, "feature_enabled", lambda *_: False)
    monkeypatch.setattr(staff_views, "prepared_reason", lambda *_: "")
    monkeypatch.setattr(staff_views, "MembershipErasureRequest", mock.MagicMock())
    link = f"https://makers.example.test/member/your-data/1/{JOB}"

    def state(*, status="available", walk_in=False, space=PAUSED, during=True, days=1):
        files.return_value.filter.return_value.exists.return_value = during
        jobs = mock.MagicMock()
        jobs.filter.return_value.first.return_value = Row(
            pk=JOB, status=status, expires_at=timezone.now() + timedelta(days=days))
        monkeypatch.setattr(staff_views, "subject_jobs", lambda *_: jobs)
        return staff_views._state("root", Row(pk=1, lifecycle_state=space), Row(pk=3, is_walk_in=walk_in))["person_link"]
    assert state() == link
    assert not any((state(status="running"), state(walk_in=True), state(space=ACTIVE), state(during=False), state(days=-1)))


def test_the_sweep_also_makes_the_operators_file_in_a_paused_space(monkeypatch):
    """Without a resident worker the hourly sweep is the only thing that makes the file."""
    seen = []

    def rows(name):
        job = Row(pk=name, makerspace_id=1, status="pending", expires_at=timezone.now() + timedelta(days=1))
        return Row(filter=lambda **_: [job])

    monkeypatch.setattr(subject_tasks.rbac, "scope_for_scheduled_work", lambda _rows, **_more: rows("scheduled"))
    monkeypatch.setattr(subject_tasks, "operator_files", lambda: rows("operator"))
    monkeypatch.setattr(subject_tasks.rotation, "turn", lambda jobs, label, limit: jobs)
    monkeypatch.setattr(subject_tasks, "fanout_tenant_write", lambda *args, **kwargs: nullcontext(True))
    monkeypatch.setattr(subject_tasks, "run_subject_export", lambda pk: seen.append(
        (pk, servability.servable_states(), write_policy.SUSPENDED in write_policy._permits.get())))
    assert subject_tasks.sweep_subject_exports_task.run() == {"processed": 2, "skipped": 0}
    assert seen == [("scheduled", (ACTIVE,), False), ("operator", (ACTIVE, PAUSED), True)]


# --- With a database ---------------------------------------------------------------------------------------------

@pytest.mark.django_db(transaction=True)
def test_the_whole_way_in_a_paused_space(subject_setup, monkeypatch):  # noqa: F811
    from apps.data_export import storage

    member, other, space, _foreign, _membership = subject_setup
    monkeypatch.setattr("apps.data_export.subject_views.run_subject_export_task.delay", lambda *_: None)
    monkeypatch.setattr(storage, "upload_archive", lambda *_: None)
    monkeypatch.setattr(storage, "signed_archive_url", lambda *_: "https://files.example.test/one.zip")
    before = DataExportJob.objects.create(
        makerspace=space, requested_by=member, fidelity="SUBJECT", prepared_by_staff=True, status="available",
        object_key="x", expires_at=timezone.now() + timedelta(days=1))
    DataExportJob.objects.filter(pk=before.pk).update(created_at=timezone.now() - timedelta(days=2))
    Makerspace.objects.filter(pk=space.pk).update(lifecycle_state=PAUSED)
    SpaceControlState.objects.update_or_create(makerspace=space, defaults={
        "suspended_at": timezone.now(), "suspension_reason": "Unpaid"})
    # A real sign-in: only the token of a live platform superadmin opens a paused space for a write (#195).
    root = bearer_client(User.objects.create_user(
        username="paused-root", password="pw", role="superadmin", access_status="active", account_kind="platform",
        is_superuser=True, is_staff=True), recent=True)
    page = reverse("admin-member-data-export", args=[space.pk, member.pk])
    assert root.post(page, {"reason": "By e-mail"}, format="json").status_code == 202
    job = DataExportJob.objects.latest("created_at")
    subject_tasks.sweep_subject_exports_task.run()
    job.refresh_from_db()
    assert job.status == "available"
    assert root.get(page).data["person_link"].endswith(f"/member/your-data/{space.pk}/{job.pk}")
    mine = client_for(member)
    assert mine.post(url("member-subject-export-download", space, job)).status_code == 200
    assert mine.post(url("member-subject-export-download", space, before)).status_code == 423
    assert mine.get(url("member-subject-export-list", space)).status_code != 200
    # Another member of the space learns nothing: this person's file answers exactly like one that does not exist.
    answers = [client_for(other).post(url("member-subject-export-download", space, Row(pk=pk))) for pk in (job.pk, JOB)]
    assert answers[0].status_code == answers[1].status_code == 423 and answers[0].content == answers[1].content
    stranger = client_for(User.objects.create_user(username="paused-stranger", access_status="active"))
    assert stranger.post(url("member-subject-export-download", space, job)).status_code == 404
    assert MakerspaceMembership.objects.filter(user=member, makerspace=space).exists()
