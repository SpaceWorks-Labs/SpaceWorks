from unittest.mock import Mock

import pytest
from django.core.cache import cache

from apps.audit import services as audit
from apps.data_export.models import DataExportJob
from apps.data_export.subject_services import create_subject_export
from tests.bookings.test_models import make_booking, make_space as make_bookable_space
from tests.data_export.portable_helpers import make_job, make_user
from tests.data_export.test_merged_fields import _merge
from tests.data_export.test_subject_access import client_for, files_for, subject_setup, url  # noqa: F401


pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("failure_code", ["internal_error", "storage_error", "deadline_exceeded"])
def test_personal_export_retry_uses_same_window_and_caps_attempts(subject_setup, monkeypatch, failure_code):
    member, _, space, _, _ = subject_setup
    dispatch = Mock()
    monkeypatch.setattr("apps.data_export.subject_views.dispatch", dispatch)
    client = client_for(member)
    endpoint = url("member-subject-export-list", space)

    job_ids = []
    for _ in range(3):
        response = client.post(endpoint, {}, format="json")
        assert response.status_code == 202
        assert (response.json()["status"], response.json()["failure_code"]) == ("pending", "")
        job_id = response.json()["id"]
        job_ids.append(job_id)
        DataExportJob.objects.filter(pk=job_id).update(status="failed", failure_code=failure_code)

    assert len(set(job_ids)) == 3
    assert dispatch.call_count == 3
    for _ in range(2):
        response = client.post(endpoint, {}, format="json")
        assert (response.status_code, response.json()["code"]) == (429, "throttled")
        cache.clear()
    assert DataExportJob.objects.filter(requested_by=member).count() == 3
    assert dispatch.call_count == 3


def test_quota_refusals_do_not_spend_personal_export_attempts(subject_setup, monkeypatch, settings):
    member, other, space, _, _ = subject_setup
    settings.MANAGED_PLANS_ENABLED = False
    space.resource_limit_overrides = {"data_exports": 1}
    space.save(update_fields=("resource_limit_overrides",))
    occupying = make_job(space, other, fidelity="REDACTED")
    dispatch = Mock()
    monkeypatch.setattr("apps.data_export.subject_views.dispatch", dispatch)
    client = client_for(member)
    endpoint = url("member-subject-export-list", space)

    for _ in range(3):
        response = client.post(endpoint, {}, format="json")
        assert (response.status_code, response.json()["code"]) == (400, "limit_reached")
    assert not DataExportJob.objects.filter(requested_by=member).exists()
    dispatch.assert_not_called()

    DataExportJob.objects.filter(pk=occupying.pk).update(status="failed", failure_code="storage_error")
    response = client.post(endpoint, {}, format="json")
    assert response.status_code == 202
    assert (response.json()["status"], response.json()["failure_code"]) == ("pending", "")
    dispatch.assert_called_once()


def test_personal_archive_keeps_merged_shell_booking_owner_and_audit_actor(subject_setup):
    member, other, space, foreign, _ = subject_setup
    shell = make_user("subject-history-shell")
    room = make_bookable_space(space)
    booking = make_booking(room, member=shell)
    make_booking(room, member=other)
    make_booking(make_bookable_space(foreign), member=shell)
    entry = audit.record(shell, "subject.shell_fixture", makerspace=space, target=other)
    _merge(shell, member)

    files, _ = files_for(create_subject_export(member, space))
    assert [(row["id"], row["member_id"]) for row in files["bookings/bookings.json"]] == [(booking.pk, shell.pk)]
    audit_row = next(row for row in files["audit/audit_log.json"] if row["id"] == entry.pk)
    assert audit_row["actor_id"] == shell.pk
    assert audit_row["target_id"] is None
