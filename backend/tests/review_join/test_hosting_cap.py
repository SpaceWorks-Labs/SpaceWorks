"""SECURITY-REVIEW-JOIN F-9: the per-person hosting-request cap keys on the raw lower-cased address.

`ada+1@example.test` is the same mailbox as `ada@example.test` but a different cap bucket, so the cap of three is
trivially bypassed. The fourth request through a plus-tagged alias must be silently not created (test FAILS).
"""
import pytest

from apps.hosting_requests import workflow
from apps.hosting_requests.models import HostingRequest
from tests.hosting_requests.conftest import managed  # noqa: F401 -- fixture
from tests.hosting_requests.helpers import SUBMIT, anonymous, payload, set_rates

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("managed")]


def test_plus_tagged_alias_shares_the_cap(monkeypatch, django_capture_on_commit_callbacks):
    set_rates(monkeypatch, hosting_request_email="100/day", hosting_request_submit="100/hour")
    with django_capture_on_commit_callbacks(execute=True):
        for n in range(workflow.MAX_OPEN_PER_PERSON):
            anonymous().post(SUBMIT, payload(space_name=f"Space number {n}"), format="json")
        anonymous().post(SUBMIT, payload(applicant_email="ada+1@example.test", space_name="Alias space"), format="json")
    mailbox = HostingRequest.objects.filter(applicant_email__startswith="ada").count()
    assert mailbox == workflow.MAX_OPEN_PER_PERSON
