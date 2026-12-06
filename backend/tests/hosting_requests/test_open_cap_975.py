"""Decision 975: at most 3 open hosting requests per person, and the applications open/closed switch."""
import pytest
from django.utils import timezone

from apps.hosting_requests import workflow
from apps.hosting_requests.models import HostingRequest
from apps.hosting_requests.serializers import ACK
from tests.hosting_requests.helpers import SUBMIT, anonymous, payload, set_rates

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("managed")]


@pytest.fixture(autouse=True)
def _generous_throttles(monkeypatch):
    set_rates(monkeypatch, hosting_request_email="100/day", hosting_request_submit="100/hour")


def submit(**overrides):
    return anonymous().post(SUBMIT, payload(**overrides), format="json")


def test_a_person_can_have_three_open_requests_and_the_fourth_is_silently_not_created(django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        answers = [submit(space_name=f"Space number {n}") for n in range(4)]
    assert all(r.status_code == 202 and r.data == ACK for r in answers)  # indistinguishable: nothing is revealed
    assert HostingRequest.objects.filter(applicant_email="ada@example.test").count() == workflow.MAX_OPEN_PER_PERSON == 3


def test_a_decided_request_frees_a_slot(django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        for n in range(3):
            submit(space_name=f"Space number {n}")
    first = HostingRequest.objects.filter(applicant_email="ada@example.test").order_by("pk").first()
    HostingRequest.objects.filter(pk=first.pk).update(status="withdrawn", withdrawn_at=timezone.now())
    assert workflow.under_open_cap("Ada@Example.test")
    with django_capture_on_commit_callbacks(execute=True):
        submit(space_name="Space number 4")
    assert HostingRequest.objects.filter(applicant_email="ada@example.test").count() == 4


def test_the_cap_is_per_address_not_global(django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        for n in range(3):
            submit(space_name=f"Space number {n}")
        submit(applicant_email="grace@example.test", space_name="Another space")
    assert HostingRequest.objects.filter(applicant_email="grace@example.test").count() == 1


def test_closing_applications_stops_new_requests_but_not_the_existing_ones(settings, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        assert submit().status_code == 202
    settings.HOSTING_APPLICATIONS_OPEN = False
    closed = submit(space_name="Late space")
    assert closed.status_code == 404
    assert HostingRequest.objects.count() == 1
    settings.HOSTING_APPLICATIONS_OPEN = True
    with django_capture_on_commit_callbacks(execute=True):
        assert submit(space_name="Late space").status_code == 202
