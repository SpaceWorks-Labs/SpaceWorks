"""FLOW-PLATFORM: every hosting-request edit in every status (decision 1123).

Statuses: invited, pending_verification, submitted, changes_requested, accepted, rejected, withdrawn. The
transition table is `workflow.ALLOWED`; each operation below is run from ALL seven statuses, the allowed ones
move exactly once and write one audit row, the others answer 409/404 and change nothing.
"""
import pytest
from django.http import Http404

from apps.audit.models import AuditLog
from apps.hosting_requests import provision, workflow
from apps.hosting_requests.exceptions import HostingRequestConflict
from apps.hosting_requests.models import HostingRequest
from tests.hosting_requests.helpers import invited_row, payload, public_row, space, space_manager, superadmin

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("managed")]
S = HostingRequest.Status
ALL = [s.value for s in S]


def _fields(status):
    """The columns the table's CHECK constraints demand for a row already in ``status``."""
    from datetime import timedelta

    from django.utils import timezone

    now = timezone.now()
    extra = {}
    if status == S.CHANGES_REQUESTED:
        extra.update(changes_note="Please describe the equipment you plan to host.", changes_requested_at=now)
    if status in (S.ACCEPTED, S.REJECTED):
        extra["decided_at"] = now
    if status == S.REJECTED:
        extra["rejection_reason"] = "Not a fit for this platform."
    if status == S.WITHDRAWN:
        extra["withdrawn_at"] = now
    return extra


def _public(status):
    return public_row(status=status, **_fields(status))


def _invited(status, **kwargs):
    return invited_row(status=status, **{**_fields(status), **kwargs})


def _audited(action):
    return AuditLog.objects.filter(action=action).count()


@pytest.mark.parametrize("status", ALL)
def test_request_changes_moves_only_a_submitted_request(status, django_capture_on_commit_callbacks):
    row, _ = _public(status)
    note = "Please describe the equipment you plan to host."
    if status == S.SUBMITTED:
        with django_capture_on_commit_callbacks(execute=True):
            moved = workflow.request_changes(superadmin(), row.pk, note)
        assert moved.status == S.CHANGES_REQUESTED and moved.changes_note == note
        assert _audited("hosting_request.changes_requested") == 1
    else:
        with pytest.raises(HostingRequestConflict):
            workflow.request_changes(superadmin(), row.pk, note)
        row.refresh_from_db()
        assert row.status == status and _audited("hosting_request.changes_requested") == 0


@pytest.mark.parametrize("status", ALL)
def test_a_resubmission_is_taken_only_from_changes_requested(status, django_capture_on_commit_callbacks):
    row, raw = _public(status)
    if status == S.CHANGES_REQUESTED:
        with django_capture_on_commit_callbacks(execute=True):
            back = workflow.resubmit(raw, {"space_name": "Renamed Space"}, "fixed")
        assert back.status == S.SUBMITTED and back.space_name == "Renamed Space"
        assert _audited("hosting_request.resubmitted") == 1
    else:
        with pytest.raises(HostingRequestConflict):
            workflow.resubmit(raw, {"space_name": "Renamed Space"}, "fixed")
        row.refresh_from_db()
        assert row.status == status and row.space_name == "Row Space" and _audited("hosting_request.resubmitted") == 0


@pytest.mark.parametrize("status", ALL)
def test_opening_a_link_verifies_only_a_pending_request_and_is_a_read_otherwise(status, django_capture_on_commit_callbacks):
    row, raw = _public(status)
    with django_capture_on_commit_callbacks(execute=True):
        opened = workflow.open_by_token(raw)
    if status == S.PENDING_VERIFICATION:
        assert opened.status == S.SUBMITTED and _audited("hosting_request.submitted") == 1
    else:
        assert opened.status == status and _audited("hosting_request.submitted") == 0


@pytest.mark.parametrize("status", ALL)
def test_rejecting_is_allowed_from_submitted_accepted_and_changes_requested_only(status, django_capture_on_commit_callbacks):
    row, _ = _public(status)
    reason = "This does not fit the platform's hosting rules."
    if status in (S.SUBMITTED, S.ACCEPTED, S.CHANGES_REQUESTED):
        with django_capture_on_commit_callbacks(execute=True):
            assert workflow.reject(superadmin(), row.pk, reason).status == S.REJECTED
        assert _audited("hosting_request.rejected") == 1
    else:
        with pytest.raises(HostingRequestConflict):
            workflow.reject(superadmin(), row.pk, reason)
        assert _audited("hosting_request.rejected") == 0


@pytest.mark.parametrize("status", ALL)
def test_approve_and_create_runs_only_from_submitted_or_accepted(status):
    row, _ = _public(status)
    root = superadmin()
    if status in (S.SUBMITTED, S.ACCEPTED):
        request, made = provision.approve_and_create(root, row.pk)
        assert request.created_makerspace_id == made.pk and request.status == S.ACCEPTED
        with pytest.raises(HostingRequestConflict):  # a second approval never creates a second space
            provision.approve_and_create(root, row.pk)
    else:
        with pytest.raises(HostingRequestConflict):
            provision.approve_and_create(root, row.pk)
        row.refresh_from_db()
        assert row.status == status and row.created_makerspace_id is None


@pytest.mark.parametrize("status", ALL)
def test_an_invitation_is_cancelled_only_from_invited_or_pending_verification(status):
    lab = space(f"inv-cancel-{status}".replace("_", "-"))
    manager = space_manager(lab)
    row, _ = _invited(status, makerspace=lab, invited_by=manager)
    if status in (S.INVITED, S.PENDING_VERIFICATION):
        assert workflow.cancel_invitation(manager, pk=row.pk, makerspace_id=lab.pk).status == S.WITHDRAWN
        assert _audited("hosting_request.invitation_cancelled") == 1
    else:
        with pytest.raises(HostingRequestConflict):
            workflow.cancel_invitation(manager, pk=row.pk, makerspace_id=lab.pk)
        row.refresh_from_db()
        assert row.status == status and _audited("hosting_request.invitation_cancelled") == 0


@pytest.mark.parametrize("status", ALL)
def test_an_invitation_answer_is_taken_only_while_the_invitation_is_open(status, django_capture_on_commit_callbacks):
    lab = space(f"inv-answer-{status}".replace("_", "-"))
    row, raw = _invited(status, makerspace=lab)
    data = payload(applicant_email="invitee@example.test")
    if status in (S.INVITED, S.PENDING_VERIFICATION):
        with django_capture_on_commit_callbacks(execute=True):
            assert workflow.submit_invited(raw, data).status == S.PENDING_VERIFICATION
        assert _audited("hosting_request.invitation_answered") == 1
    else:
        with pytest.raises(Http404):  # a closed invitation is indistinguishable from an unknown one
            workflow.submit_invited(raw, data)
        assert _audited("hosting_request.invitation_answered") == 0


def test_an_expired_invitation_answers_like_an_unknown_one():
    from datetime import timedelta

    from django.utils import timezone

    lab = space("inv-expired")
    _row, raw = invited_row(makerspace=lab, invite_expires_at=timezone.now() - timedelta(minutes=1))
    with pytest.raises(Http404):
        workflow.submit_invited(raw, payload(applicant_email="invitee@example.test"))
    with pytest.raises(Http404):
        workflow.resolve_invitation(raw)


@pytest.mark.parametrize("status", ALL)
def test_an_organization_invitation_cancel_follows_the_same_table(status):
    from tests.hosting_requests.helpers import member_governor, owned_space

    _lab, organization = owned_space(f"org-cancel-{status}".replace("_", "-"))
    governor = member_governor(organization, f"org-governor-{status}".replace("_", "-"))
    row, _ = _invited(status, organization=organization, invited_by=governor)
    if status in (S.INVITED, S.PENDING_VERIFICATION):
        assert workflow.cancel_invitation(governor, pk=row.pk, organization_id=organization.pk).status == S.WITHDRAWN
        assert _audited("hosting_request.invitation_cancelled") == 1
    else:
        with pytest.raises(HostingRequestConflict):
            workflow.cancel_invitation(governor, pk=row.pk, organization_id=organization.pk)
        row.refresh_from_db()
        assert row.status == status and _audited("hosting_request.invitation_cancelled") == 0
