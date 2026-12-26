"""Decision 2125 (persona-fx-setup F7): staff serve a data or erasure request that arrived by e-mail."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.data_export import storage, subject_services
from apps.data_export.models import DataExportJob
from apps.data_export.subject_services import create_subject_export, require_subject_access, run_subject_export
from apps.makerspaces import membership_erasure
from apps.makerspaces.models import Makerspace, MembershipErasureRequest
from tests.accounts.account_factories import make_membership, make_staff
from tests.data_export.test_subject_access import client_for, files_for, subject_setup, url  # noqa: F401

REASON = "Request received by e-mail on 3 March 2026"


@pytest.fixture
def gates(monkeypatch):
    """The switches and the membership lookup, without a database."""
    seen = SimpleNamespace(features=[], modules=[], member=object())
    monkeypatch.setattr(subject_services, "require_feature", lambda _space, key: seen.features.append(key))
    monkeypatch.setattr(subject_services, "require_module", lambda _space, key: seen.modules.append(key))
    monkeypatch.setattr(subject_services, "own_data_membership", lambda *_: seen.member)
    return seen


def test_only_a_staff_prepared_export_skips_the_members_switch(gates):
    person, space = User(pk=9), SimpleNamespace(pk=4)
    require_subject_access(person, space)
    assert gates.features == ["membership.self_export"]
    require_subject_access(person, space, prepared_by_staff=True)
    assert gates.features == ["membership.self_export"] and gates.modules == ["member_accounts"] * 2
    gates.member = None
    with pytest.raises(ValidationError):
        require_subject_access(person, space, prepared_by_staff=True)
    require_subject_access(User(pk=9, is_walk_in=True), space, prepared_by_staff=True)
    with pytest.raises(ValidationError):
        require_subject_access(User(pk=9, is_walk_in=True), space)


@pytest.mark.parametrize("person, prepared", [(User(pk=9), True), (User(pk=9, is_walk_in=True), False)])
def test_staff_are_refused_a_members_file(monkeypatch, person, prepared):
    monkeypatch.setattr(subject_services, "subject_write", lambda _: nullcontext())
    monkeypatch.setattr(subject_services, "lock_makerspace", lambda pk, **_: SimpleNamespace(pk=pk))
    monkeypatch.setattr(subject_services, "subject_jobs", lambda *_: pytest.fail("the file was looked up"))
    job = SimpleNamespace(pk=1, makerspace_id=4, prepared_by_staff=prepared)
    with pytest.raises(PermissionDenied):
        subject_services.signed_download(job, person, handed_over_by=User(pk=1))


def test_a_recorded_erasure_keeps_the_reason_for_the_queue_and_the_log(monkeypatch):
    rows, log = [], []
    membership = SimpleNamespace(pk=7, makerspace_id=4, user=User(pk=9))
    manager = SimpleNamespace(select_for_update=lambda: SimpleNamespace(get=lambda **_: membership))
    monkeypatch.setattr(membership_erasure.transaction, "atomic", nullcontext)
    monkeypatch.setattr(membership_erasure, "_lock", lambda pk: SimpleNamespace(pk=pk))
    monkeypatch.setattr(membership_erasure, "MakerspaceMembership", SimpleNamespace(objects=manager))
    monkeypatch.setattr(membership_erasure, "MembershipErasureRequest", SimpleNamespace(
        objects=SimpleNamespace(create=lambda **values: rows.append(values) or SimpleNamespace(pk=3))))
    monkeypatch.setattr(membership_erasure.audit, "record", lambda *args, **fields: log.append((args, fields["meta"])))
    told = []
    monkeypatch.setattr("apps.makerspaces.notifications_l4.notify_erasure_recorded", lambda row: told.append(row.pk))
    membership_erasure.record_erasure("staff", membership, REASON)
    assert told == [3]  # decision 2364: the person hears of it at once
    membership.user = User(pk=9, is_walk_in=True)
    membership_erasure.record_erasure("staff", membership, REASON)
    assert told == [3]  # a walk-in has no sign-in to read it with
    membership.user = User(pk=9, access_status="restricted")
    membership_erasure.record_erasure("staff", membership, REASON)
    assert told == [3]  # no message reaches a limited account, so the queue must not say that it was told
    del log[1:]
    assert rows[0]["member_note"] == REASON and rows[0]["membership"] is membership
    assert log == [(("staff", "membership.erasure_recorded"), {"membership_id": 7, "request_id": 3, "reason": REASON})]


# --- With a database ---------------------------------------------------------------------------------------------

def _staff_url(name, space, person, job_id=None):
    return reverse(name, args=[space.pk, person.pk, *([job_id] if job_id else [])])


@pytest.fixture
def desk(subject_setup, monkeypatch):  # noqa: F811
    member, other, local, _foreign, _membership = subject_setup
    Makerspace.objects.filter(pk=local.pk).update(enabled_features=["membership.erasure"])
    monkeypatch.setattr("apps.data_export.subject_views.run_subject_export_task.delay", lambda *_: None)
    monkeypatch.setattr(storage, "upload_archive", lambda *_: None)
    monkeypatch.setattr(storage, "delete_object", lambda *_: True)
    monkeypatch.setattr(storage, "signed_archive_url", lambda *_: "https://files.example.test/one.zip")
    return SimpleNamespace(member=member, other=other, space=local, staff=make_staff(local, username="desk-staff"))


@pytest.mark.django_db(transaction=True)
def test_the_prepared_file_is_the_members_own_and_only_theirs(desk, monkeypatch):
    told = []
    monkeypatch.setattr("apps.makerspaces.notifications_l4.notify_data_export_ready",
                        lambda membership, job: told.append((membership.user_id, job)))
    staff, member = client_for(desk.staff), client_for(desk.member)
    prepare = _staff_url("admin-member-data-export", desk.space, desk.member)
    assert member.get(url("member-subject-export-list", desk.space)).status_code == 404
    assert staff.post(prepare, {"reason": " "}, format="json").status_code == 400
    response = staff.post(prepare, {"reason": REASON}, format="json")
    assert response.status_code == 202 and response.data["can_download"] is False
    job = DataExportJob.objects.get()
    assert (job.requested_by_id, job.prepared_by_staff) == (desk.member.pk, True)
    row = AuditLog.objects.get(action="subject_export.prepared_by_staff")
    assert (row.actor_id, row.meta) == (desk.staff.pk, {"reason": REASON})
    run_subject_export(job.pk)
    assert told == [(desk.member.pk, str(job.pk))]
    assert staff.get(prepare).data["latest"]["status"] == "available"
    assert staff.post(_staff_url("admin-member-data-export-download", desk.space, desk.member, job.pk)).status_code == 403
    listed = member.get(url("member-subject-export-list", desk.space))
    assert [str(item["id"]) for item in listed.data["results"]] == [str(job.pk)]
    assert member.post(url("member-subject-export-download", desk.space, job)).status_code == 200
    assert member.post(url("member-subject-export-list", desk.space), {}, format="json").status_code == 404
    assert client_for(desk.other).get(url("member-subject-export-list", desk.space)).status_code == 404


@pytest.mark.django_db(transaction=True)
def test_the_prepared_export_equals_the_members_own(desk):
    Makerspace.objects.filter(pk=desk.space.pk).update(enabled_features=["membership.self_export"])
    desk.space.refresh_from_db()
    own = create_subject_export(desk.member, desk.space)
    own_files, own_manifest = files_for(own)
    DataExportJob.objects.filter(pk=own.pk).update(created_at=timezone.now() - timedelta(days=2))
    prepared_files, prepared_manifest = files_for(
        create_subject_export(desk.member, desk.space, prepared_by=desk.staff, reason=REASON))
    assert own_files.keys() == prepared_files.keys()
    assert own_manifest["row_counts"] == prepared_manifest["row_counts"]
    for name in own_files.keys() - {"manifest.json"}:
        assert own_files[name] == prepared_files[name], name


@pytest.mark.django_db(transaction=True)
def test_a_walk_ins_file_is_handed_over_by_staff_and_audited(desk):
    walk_in = User.objects.create_user(username="desk-walk-in", is_walk_in=True)
    make_membership(walk_in, desk.space)
    staff = client_for(desk.staff)
    assert staff.post(_staff_url("admin-member-data-export", desk.space, walk_in), {"reason": REASON},
                      format="json").data["can_download"] is True
    job = DataExportJob.objects.get()
    run_subject_export(job.pk)
    assert staff.post(_staff_url("admin-member-data-export-download", desk.space, walk_in, job.pk)).status_code == 200
    assert AuditLog.objects.get(action="subject_export.handed_over").actor_id == desk.staff.pk
    assert client_for(desk.member).post(
        _staff_url("admin-member-data-export-download", desk.space, walk_in, job.pk)).status_code in {403, 404}


@pytest.mark.django_db(transaction=True)
def test_a_recorded_erasure_waits_in_the_same_queue(desk):
    staff = client_for(desk.staff)
    record = _staff_url("admin-member-erasure-record", desk.space, desk.member)
    state = _staff_url("admin-member-data-export", desk.space, desk.member)
    assert staff.get(state).data["can_record_erasure"] is True
    assert staff.post(record, {}, format="json").status_code == 400
    assert staff.post(record, {"reason": REASON}, format="json").status_code == 201
    assert staff.post(record, {"reason": REASON}, format="json").status_code == 400
    assert staff.get(state).data["can_record_erasure"] is False
    row = MembershipErasureRequest.objects.get()
    assert row.status == "requested"
    queue = staff.get(reverse("admin-membership-erasure-requests", args=[desk.space.pk])).json()["results"]
    assert [(item["id"], item["member_note"]) for item in queue] == [(row.pk, REASON)]
    stranger = User.objects.create_user(username="desk-stranger")
    assert staff.post(_staff_url("admin-member-erasure-record", desk.space, stranger), {"reason": REASON},
                      format="json").status_code == 404
