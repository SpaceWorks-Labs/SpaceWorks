import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.hosting_requests.models import HostingRequest
from tests.hosting_requests.helpers import SUBMIT, anonymous, payload, public_row

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("managed")]


def request_for_changes(kind, location):
    return public_row(status=HostingRequest.Status.CHANGES_REQUESTED, requested_kind=kind, location=location,
                      changes_note="Please update the request.", changes_requested_at=timezone.now())


def test_organization_resubmits_without_a_location():
    row, token = request_for_changes("organization", "")
    response = anonymous().post(reverse("public-hosting-request-resubmit"), {"token": token, "location": ""}, format="json")
    assert response.status_code == 200
    assert response.data["status"] == "submitted"
    row.refresh_from_db()
    assert (row.status, row.location) == (HostingRequest.Status.SUBMITTED, "")
    assert AuditLog.objects.filter(action="hosting_request.resubmitted", target_id=str(row.pk)).count() == 1


def test_makerspace_blank_location_is_refused_exactly_as_on_create():
    row, token = request_for_changes("makerspace", "Existing location")
    client = anonymous()
    create = client.post(SUBMIT, payload(location=""), format="json")
    resubmit = client.post(reverse("public-hosting-request-resubmit"), {"token": token, "location": ""}, format="json")
    for response in (create, resubmit):
        assert response.status_code == 400
        assert response.data == {"location": ["Tell us where the makerspace is."]}
        assert response.data["location"][0].code == "invalid"
    row.refresh_from_db()
    assert (row.status, row.location) == (HostingRequest.Status.CHANGES_REQUESTED, "Existing location")
    assert not AuditLog.objects.filter(action="hosting_request.resubmitted", target_id=str(row.pk)).exists()
