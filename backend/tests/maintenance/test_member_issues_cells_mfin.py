"""MACH-FINISH: the member issue report route, by URL name, with exact outcomes for roles, tenancy and the closed switch."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.maintenance.models import IssueReport
from tests.maintenance.l16_helpers import loan, switch, world
from tests.return_helpers import authenticated_client, make_user

pytestmark = pytest.mark.django_db
OFF = ("inventory.issue_reporting", "machines.issue_reporting", "bookings.issue_reporting")


def _report(client, w, loan_id):
    body = {"makerspace_id": w.space.pk, "loan_id": loan_id, "title": "Tip is loose",
            "description": "The tip wobbles and does not heat."}
    return client.post(reverse("member-issues"), body, format="json")


def test_anonymous_is_refused_with_not_authenticated_and_the_borrower_files_one_report():
    w = world("mfin-mi-live")
    request, borrower = loan(w)
    anon = _report(APIClient(), w, request.pk)
    assert (anon.status_code, anon.data["code"]) == (401, "not_authenticated")
    assert not IssueReport.objects.filter(makerspace=w.space).exists()
    filed = _report(authenticated_client(borrower), w, request.pk)
    assert filed.status_code == 201, filed.content
    issue = IssueReport.objects.get(pk=filed.json()["id"])
    assert (issue.reporter_id, issue.product_id, issue.makerspace_id) == (borrower.pk, w.product.pk, w.space.pk)


def test_a_stranger_naming_the_loan_is_refused_exactly_like_one_naming_a_missing_loan():
    w = world("mfin-mi-ten")
    request, borrower = loan(w)
    stranger = authenticated_client(make_user("mfin-mi-stranger", access_status="active"))
    real, gone = _report(stranger, w, request.pk), _report(stranger, w, 2_147_000_000)
    assert (real.status_code, real.content) == (gone.status_code, gone.content), (real.content, gone.content)
    assert (real.status_code, real.json()["code"]) == (403, "reporter_not_eligible")
    assert not IssueReport.objects.filter(makerspace=w.space).exists()
    assert _report(authenticated_client(borrower), w, request.pk).status_code == 201


def test_with_every_reporting_switch_off_the_route_is_a_404_and_turning_it_on_restores_it():
    w = world("mfin-mi-off")
    request, borrower = loan(w)
    client = authenticated_client(borrower)
    switch(w.space, off=OFF)
    closed = _report(client, w, request.pk)
    assert closed.status_code == 404, closed.content
    assert not IssueReport.objects.filter(makerspace=w.space).exists()
    switch(w.space, on=OFF)
    assert _report(client, w, request.pk).status_code == 201
