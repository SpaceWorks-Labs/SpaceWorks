"""persona-fx-workshop F7 and F10: the reporter's rejection notice, and the currency a quote starts in. Database-free."""

from types import SimpleNamespace as NS

import pytest

from apps.accounts.models import User
from apps.maintenance.models import IssueReport
from apps.maintenance.repairs import loan_borrower_notices, repair_closed_notices as closed
from apps.makerspaces.models import Makerspace


def space():
    return Makerspace(pk=1, name="Lab", slug="lab", timezone="Europe/Berlin")


def capture(monkeypatch, module):
    sent = []
    monkeypatch.setattr(module, "fanout", lambda **given: sent.append(given) or NS(scheduled=True, failed_counts={}))
    monkeypatch.setattr(module, "local_link", lambda *parts: "/link")
    return sent


def issue(**fields):
    reporter = User(pk=7, username="ana", email="ana@example.org")
    return IssueReport(**{"pk": 9, "makerspace": space(), "area": "machines", "source": "machine_job", "reporter": reporter,
                          "title": "Lens cracked", "resolution": "Known wear, still safe.", "state": "rejected", **fields})


def test_f10_a_rejected_reporter_is_told_once_with_the_reason(monkeypatch):
    sent, mails = capture(monkeypatch, closed), []
    monkeypatch.setattr(closed, "direct_mail_unless_routed", lambda **given: mails.append(given))
    monkeypatch.setattr("apps.maintenance.repairs.notify.subject_label", lambda row: "Laser A")
    row = issue()
    closed.notify_reporter.__wrapped__(row, "rejected")
    assert len(sent) == len(mails) == 1 and sent[0]["owner"].pk == 7 and sent[0]["context"]["outcome"] == "rejected"
    text = mails[0]["text"]
    assert "closed without a repair" in text and "Known wear, still safe." in text and "Laser A at Lab" in text
    # A later repair is news of its own, and "fixed" says nothing of the staff note.
    assert closed._revision(row, "rejected") != closed._revision(row)
    assert "Known wear" not in closed.copy(row)[1]
    assert closed.notify_reporter.__wrapped__(issue(source="staff"), "rejected") is None and len(sent) == 1


@pytest.mark.parametrize("outcome", ["fixed", "rejected"])
def test_f10_a_borrower_who_reported_it_is_not_told_twice(monkeypatch, outcome):
    sent, row = capture(monkeypatch, loan_borrower_notices), issue(source="loan")
    loan = NS(pk=3, requester_id=7, requester=row.reporter, requester_contact_email="ana@example.org")
    monkeypatch.setattr(loan_borrower_notices, "_loan", lambda _issue: loan)
    monkeypatch.setattr("apps.accounts.principal_guards.is_anonymous_requester", lambda _user: False)
    monkeypatch.setattr("apps.maintenance.repairs.notify.subject_label", lambda _row: "Drill")
    assert loan_borrower_notices.notify_borrower.__wrapped__(row, outcome) is None and not sent
    loan.requester_id, loan.requester, loan.requester_contact_email = 8, User(pk=8, email="b@example.org"), ""
    assert loan_borrower_notices.notify_borrower.__wrapped__(row, outcome) and len(sent) == 1


def test_f7_the_issue_page_offers_the_spaces_own_currency(monkeypatch):
    from apps.maintenance.repairs.serializers_issues import IssueReportDetailSerializer
    monkeypatch.setattr("apps.maintenance.ledger.clean_currency", lambda space, value: f"{space.slug}-eur")
    assert "space_currency" in IssueReportDetailSerializer.Meta.fields
    assert IssueReportDetailSerializer().get_space_currency(issue()) == "lab-eur"
