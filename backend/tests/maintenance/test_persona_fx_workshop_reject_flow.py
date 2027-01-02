"""persona-fx-workshop F10 through the real route and tables (needs PostgreSQL)."""

import pytest

from apps.integrations.models_contract import NotificationEnvelope
from apps.maintenance.models import IssueReport
from apps.maintenance.repairs.repair_closed_notices import eligible
from tests.maintenance.l16_helpers import loan, world
from tests.maintenance.test_l16_issues import report, staff
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def test_rejecting_a_members_report_sends_the_reporter_one_notice():
    w = world("fxw-reject")
    request, borrower = loan(w)
    issue_id = report(authenticated_client(borrower), w, request).json()["id"]
    response = staff(w.manager).post(f"/api/v1/admin/issues/{issue_id}/reject", {"reason": "Normal wear."}, format="json")
    assert response.status_code == 200, response.content
    row = NotificationEnvelope.objects.get(event="repair_closed", source_id=str(issue_id))
    assert row.recipient_id == borrower.pk and "Normal wear." in row.message_body
    assert IssueReport.objects.get(pk=issue_id).reporter_notified_at is not None
    assert eligible(row)
