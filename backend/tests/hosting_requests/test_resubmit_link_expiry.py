"""aud-security-3 (settled): the changes link stops working when its 48 hours are over, and staff can send a fresh one."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.hosting_requests import workflow
from apps.hosting_requests.models import HostingRequest
from tests.hosting_requests.helpers import anonymous, public_row
from tests.hosting_requests.test_fp2_resubmit_location import request_for_changes

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("managed")]


def _send(token):
    return anonymous().post(reverse("public-hosting-request-resubmit"), {"token": token, "location": "Unit 4"},
                            format="json")


def test_an_expired_changes_link_is_refused_with_the_way_to_get_a_new_one():
    row, token = request_for_changes("makerspace", "Unit 1")
    HostingRequest.objects.filter(pk=row.pk).update(verification_expires_at=timezone.now() - timedelta(minutes=1))
    refused = _send(token)
    assert (refused.status_code, refused.data["code"]) == (410, "link_expired")
    assert "send you a new one" in str(refused.data["detail"])
    row.refresh_from_db()
    assert (row.status, row.location) == (HostingRequest.Status.CHANGES_REQUESTED, "Unit 1")


def test_a_resent_link_works_again(monkeypatch):
    from tests.hosting_requests.helpers import superadmin

    row, _token = request_for_changes("makerspace", "Unit 1")
    HostingRequest.objects.filter(pk=row.pk).update(verification_expires_at=timezone.now() - timedelta(minutes=1))
    sent = []
    monkeypatch.setattr(workflow.notifications, "schedule_changes_requested", lambda _row, raw: sent.append(raw))
    workflow.resend_link(superadmin(), row.pk)
    assert _send(sent[0]).status_code == 200


def test_a_row_without_an_expiry_still_resubmits():
    _row, token = public_row(status=HostingRequest.Status.CHANGES_REQUESTED, changes_note="Fix it",
                             changes_requested_at=timezone.now(), verification_expires_at=None)
    assert _send(token).status_code == 200
