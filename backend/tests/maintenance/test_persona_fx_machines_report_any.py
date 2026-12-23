"""persona-fx-machines F12 (decision 2139): an active member reports any machine of the space, unused."""

import pytest

from apps.machines.models import Machine
from apps.maintenance.models import IssueReport
from tests.machines.certification_helpers import _member
from tests.maintenance.l16_helpers import world
from tests.return_helpers import authenticated_client, make_member

pytestmark = pytest.mark.django_db
REPORT = "/api/v1/member/issues"


def _report(user, w, machine, **extra):
    return authenticated_client(user).post(REPORT, {"makerspace_id": w.space.pk, "machine_id": machine.pk,
                                                    "title": "Bed will not heat", **extra}, format="json")


def test_an_active_member_with_no_use_history_reports_printer_3_without_details():
    w = world("fx-report-any")
    printer = Machine.objects.create(makerspace=w.space, machine_type=w.kind, name="Printer 3")
    member, _ = _member(w.space, "fx-report-any-member")
    response = _report(member, w, printer)
    assert response.status_code == 201, response.content
    issue = IssueReport.objects.get(pk=response.json()["id"])
    assert (issue.source, issue.subject_type, issue.machine_id, issue.reporter_id, issue.description) == (
        "machine", "machine", printer.pk, member.pk, "")


def test_a_non_member_and_a_foreign_machine_are_refused():
    w = world("fx-report-any-no")
    stranger = make_member("fx-report-any-stranger", world("fx-report-any-elsewhere").space)
    assert _report(stranger, w, w.machine).status_code in (400, 403, 404)
    member, _ = _member(w.space, "fx-report-any-member2")
    foreign = world("fx-report-any-foreign").machine
    assert _report(member, w, foreign).status_code in (400, 403, 404)
    assert not IssueReport.objects.filter(source="machine").exists()
