"""RECOVER-PLATFORM (decision 1217): the hosting-request /control/ decision actions, run over HTTP from every status.

Statuses: invited, pending_verification, submitted, changes_requested, accepted, rejected, withdrawn. The workflow
transition table (`workflow.ALLOWED`) decides; the action reports a refusal as a message and never moves a row it
may not move. The row writers are in `test_flow_audit_platform_states.py`; this file drives the same rows through
the page the superadmin really uses.
"""
import pytest
from django.contrib.messages import get_messages

from apps.audit.models import AuditLog
from apps.hosting_requests.models import HostingRequest
from tests.hosting_requests.helpers import public_row
from tests.hosting_requests.test_flow_audit_platform_states import ALL, S, _fields, _public
from tests.r2_superadmin_local.rcp_control import post_action, super_client

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("managed")]
LABEL = "hosting_requests.hostingrequest"
REASON = "This does not fit the platform's hosting rules."


def _audited(action):
    return AuditLog.objects.filter(action=action).count()


def _errors(response):
    return [str(m) for m in get_messages(response.wsgi_request) if m.level_tag == "error"]


@pytest.mark.parametrize("status", ALL)
def test_approve_and_create_selected_acts_only_on_a_submitted_or_accepted_request(status):
    row, _ = _public(status)
    _root, client = super_client()
    response = post_action(client, LABEL, "approve_and_create_selected", [row.pk], confirm_decision="1")
    assert response.status_code == 302
    row.refresh_from_db()
    if status in (S.SUBMITTED, S.ACCEPTED):
        assert row.status == S.ACCEPTED and row.created_makerspace_id is not None
        assert not _errors(response)
    else:
        assert row.status == status and row.created_makerspace_id is None
        assert len(_errors(response)) == 1 and _errors(response)[0].startswith("Row Space:")


@pytest.mark.parametrize("status", ALL)
def test_reject_selected_acts_only_on_a_submitted_accepted_or_changes_requested_request(status):
    row, _ = _public(status)
    _root, client = super_client()
    response = post_action(client, LABEL, "reject_selected", [row.pk], confirm_decision="1", rejection_reason=REASON)
    assert response.status_code == 302
    row.refresh_from_db()
    if status in (S.SUBMITTED, S.ACCEPTED, S.CHANGES_REQUESTED):
        assert row.status == S.REJECTED and row.rejection_reason == REASON
        assert _audited("hosting_request.rejected") == 1 and not _errors(response)
    else:
        assert row.status == status
        assert _audited("hosting_request.rejected") == 0
        assert len(_errors(response)) == 1


@pytest.mark.parametrize("status", ALL)
def test_reject_selected_without_the_confirmation_step_changes_nothing(status):
    row, _ = _public(status)
    _root, client = super_client()
    page = post_action(client, LABEL, "reject_selected", [row.pk])
    assert page.status_code == 200 and b"confirm_decision" in page.content
    row.refresh_from_db()
    assert row.status == status and _audited("hosting_request.rejected") == 0


@pytest.mark.parametrize("status", ALL)
def test_request_changes_selected_acts_only_on_a_submitted_request(status):
    row, _ = _public(status)
    _root, client = super_client()
    note = "Please describe the equipment you plan to host."
    response = post_action(client, LABEL, "request_changes_selected", [row.pk], confirm_decision="1",
                           rejection_reason=note)
    assert response.status_code == 302
    row.refresh_from_db()
    if status == S.SUBMITTED:
        assert row.status == S.CHANGES_REQUESTED and row.changes_note == note
        assert _audited("hosting_request.changes_requested") == 1 and not _errors(response)
    else:
        assert row.status == status and _audited("hosting_request.changes_requested") == 0
        assert len(_errors(response)) == 1


def test_a_batch_decides_each_row_on_its_own_status():
    submitted, _ = _public(S.SUBMITTED)
    rejected, _ = public_row(status=S.REJECTED, applicant_email="other@example.test", **_fields(S.REJECTED))
    _root, client = super_client()
    response = post_action(client, LABEL, "reject_selected", [submitted.pk, rejected.pk], confirm_decision="1",
                           rejection_reason=REASON)
    assert response.status_code == 302 and len(_errors(response)) == 1
    assert HostingRequest.objects.get(pk=submitted.pk).status == S.REJECTED
    assert HostingRequest.objects.get(pk=rejected.pk).status == S.REJECTED
    assert _audited("hosting_request.rejected") == 1  # the already-rejected row was refused, not re-audited
