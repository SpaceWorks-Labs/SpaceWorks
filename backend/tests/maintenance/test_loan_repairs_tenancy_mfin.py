"""MACH-FINISH (rule 1215): the loan repair hand-off refuses another space's loan exactly like a missing one, and a damaged
return line in the HOME space answers the same route with a real 201."""
import pytest
from django.urls import reverse

from apps.evidence.storage import EvidenceValidationResult
from apps.maintenance.models import IssueReport
from tests.maintenance.l16_helpers import world
from tests.maintenance.test_loan_repair_handoff import damaged_return
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def quiet_storage(monkeypatch):
    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                        lambda evidence, max_bytes: EvidenceValidationResult(size=123, content_type="image/png"))


def test_a_foreign_loan_is_the_missing_loan_and_the_home_damaged_line_hands_off():
    home, other = world("mfin-lr-h"), world("mfin-lr-f")
    home_loan, home_line, _ = damaged_return(home)
    foreign_loan, foreign_line, _ = damaged_return(other)
    client = authenticated_client(home.im)

    def post(space_id, request_id, line_id):
        url = reverse("admin-loan-repairs", kwargs={"makerspace_id": space_id, "request_id": request_id})
        return client.post(url, {"accountability_id": line_id, "note": "Check the tip"}, format="json")

    foreign = post(home.space.pk, foreign_loan.pk, foreign_line.pk)
    missing = post(home.space.pk, 2_147_000_000, foreign_line.pk)
    assert (foreign.status_code, foreign.content) == (missing.status_code, missing.content), (foreign.content, missing.content)
    assert (foreign.status_code, foreign.data["code"]) == (404, "not_found"), foreign.data
    assert not IssueReport.objects.filter(loan_id=foreign_loan.pk).exists()
    control = post(home.space.pk, home_loan.pk, home_line.pk)
    assert (control.status_code, control.data["created"]) == (201, True), control.data
    assert IssueReport.objects.get(pk=control.data["issue_id"]).return_line_id == home_line.pk
