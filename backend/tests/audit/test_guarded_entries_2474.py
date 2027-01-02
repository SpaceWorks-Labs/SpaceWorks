"""Decision 2474: an audit entry of a guarded workflow is there and counts in every session; who did it, its target and its
details open only where the workflow's own screen does."""
import ast
import csv
import io
import re
from pathlib import Path

import pytest
from django.urls import reverse

from apps.audit.guarded_entries import LEDGER_ACTIONS, EntrySession
from apps.audit.models import AuditLog
from apps.audit.presentation_catalog import PRESENTATION_CATALOG
from tests.api_r2.session_clients import staff_client
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import make_member

APPS = Path(__file__).resolve().parents[2] / "apps"
HIDDEN = {"actor": None, "actor_display": "Shown in the browser only", "target_id": "", "target_link": None, "meta": {},
          "meta_redacted": True, "browser_only": True, "actor_not_carried": False}
#: (action, meta, sessions that read it)
ENTRIES = [
    ("event.prize.claim_submitted", {"event_id": 1}, {"browser"}),
    ("finance.event_payout.payee_submitted", {}, {"browser"}),
    ("ledger.expense_recorded", {"source_kind": "events.prize_payout"}, {"browser"}),
    ("ledger.entry_voided", {"source_kind": "something.new"}, {"browser"}),
    ("ledger.entry_created", {}, {"browser"}),
    ("event.reimbursement.claim_submitted", {}, {"browser", "phone"}),
    ("ledger.expense_recorded", {"source_kind": "events.reimbursement_direct_booking"}, {"browser", "phone"}),
    ("ledger.expense_recorded", {"source_kind": "manual"}, {"browser", "phone", "pat", "oauth"}),
    ("event.registration_answers_edited", {}, {"browser", "phone", "pat", "oauth"}),
]


@pytest.fixture
def desk(db):
    space = live_space("guarded-entries", MODULE_KEYS)
    boss, winner = make_member("guarded-entries-sm", space), make_member("guarded-entries-winner", space)
    rows = {AuditLog.objects.create(makerspace=space, actor=winner, action=action, target_type="events.event",
                                    target_id=str(900 + number), meta=meta).pk: seen
            for number, (action, meta, seen) in enumerate(ENTRIES)}
    return space, boss, winner, rows


def _results(client, url):
    answer = client.get(url)
    assert answer.status_code == 200, (url, getattr(answer, "data", answer))
    return answer.json()


KINDS = pytest.mark.parametrize("kind", ["browser", "phone", "pat"])


@KINDS
@pytest.mark.django_db(transaction=True)
def test_the_lists_keep_every_entry_and_open_only_their_own(desk, monkeypatch, kind):
    space, boss, winner, rows = desk
    client = staff_client(kind, boss, space, monkeypatch)
    readable = {pk for pk, seen in rows.items() if kind in seen}
    lists = [f"/api/v1/admin/audit-logs?makerspace={space.pk}", f"/api/v1/admin/makerspace/{space.pk}/activity?"]
    for url in lists:
        body = _results(client, url)
        found = {row["id"]: row for row in body["results"] if row["id"] in rows}
        assert set(found) == set(rows) and body["count"] >= len(rows)
        for pk, row in found.items():
            if pk in readable:
                assert (row["browser_only"], row["actor"]) == (False, winner.pk) and row["target_id"]
            else:
                assert {key: row[key] for key in HIDDEN} == HIDDEN and winner.username not in str(row)
        searches = [f"actor={winner.pk}"] + ([f"person={winner.username}"] if "audit-logs" in url else [])
        for search in searches:
            assert {row["id"] for row in _results(client, f"{url}&{search}")["results"]} == readable, search
        for number, pk in enumerate(rows):
            named = _results(client, f"{url}&target_id={900 + number}")
            assert [row["id"] for row in named["results"]] == ([pk] if pk in readable else [])
            assert named["count"] == (pk in readable)


@KINDS
@pytest.mark.django_db(transaction=True)
def test_the_people_search_and_the_reports_name_nobody_more(desk, monkeypatch, kind):
    space, boss, winner, rows = desk
    client = staff_client(kind, boss, space, monkeypatch)
    readable = sum(kind in seen for seen in rows.values())
    people = f"/api/v1/admin/makerspace/{space.pk}/activity/people?q={winner.username}"
    assert len(_results(client, people)["results"]) == bool(readable)
    ranking = _results(client, f"/api/v1/admin/makerspace/{space.pk}/analytics/audit-top-actors")
    assert {row["person_id"]: row["count"] for row in ranking["typed_rows"]}[winner.pk] == readable
    for search, expected in (("", len(rows)), (f"?actor={winner.pk}", readable)):
        answer = client.get(f"/api/v1/admin/makerspace/{space.pk}/reports/audit-trail/export{search}")
        assert answer.status_code == 200, answer
        text = b"".join(answer.streaming_content).decode("utf-8-sig") if answer.streaming else answer.content.decode("utf-8-sig")
        lines = [line for line in csv.reader(io.StringIO(text)) if "events.event" in line]
        assert len(lines) == expected
        assert sum(winner.username in line for line in lines) == readable


@pytest.mark.django_db(transaction=True)
def test_checking_one_persons_entries_needs_the_browser(desk, monkeypatch):
    space, boss, winner, _rows = desk
    url = reverse("admin-audit-verifications", args=[space.pk])
    phone, browser = staff_client("phone", boss, space, monkeypatch), staff_client("browser", boss, space, monkeypatch)
    for body in ({"actor": winner.pk}, {"target_id": "900"}):
        refused = phone.post(url, body, format="json")
        assert (refused.status_code, refused.data["code"]) == (403, "full_session_required")
    from apps.audit import verification_runs
    monkeypatch.setattr(verification_runs, "_enqueue", lambda *args, **kwargs: None)
    made = browser.post(url, {"actor": winner.pk, "target_id": "900"}, format="json")
    assert made.status_code == 202, made.data
    shown = {name: client.get(url).data["results"][0]["filters"] for name, client in (("phone", phone), ("browser", browser))}
    assert (shown["browser"]["actor"], shown["browser"]["target_id"]) == (winner.pk, "900")
    assert (shown["phone"]["actor"], shown["phone"]["target_id"]) == (None, "")


def test_a_reader_without_a_request_gets_the_narrowest_view():
    session, row = EntrySession(), AuditLog(action="event.prize.claim_submitted", meta={})
    assert session.hides(row) and not EntrySession.browser().hides(row)
    assert session.hides(AuditLog(action="event.reimbursement.requested", meta={}))


def _recorded(path):
    """The actions a module hands to the audit log, as far as they are written out."""
    strings = {node.value for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
               if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    return {value for value in strings if re.fullmatch(r"(event|finance|ledger)\.[a-z_]+\.?[a-z_]*", value)
            and value in PRESENTATION_CATALOG}


def test_every_entry_of_a_guarded_workflow_is_covered():
    """A new action in one of these modules is hidden by its prefix, or this names it."""
    files = [*(APPS / "event_reimbursements").glob("*.py"), *(APPS / "payments" / "event_payouts").glob("*.py"),
             *(APPS / "events" / "judging").glob("prize*.py"), *(APPS / "events" / "judging").glob("payout*.py"),
             APPS / "events" / "judging" / "peoples_choice_payouts.py", APPS / "payments" / "ledger_api.py"]
    actions = set().union(*map(_recorded, files))
    assert len(actions) > 70
    session = EntrySession()
    shown = {action for action in actions if not session.hides(AuditLog(action=action, meta={}))}
    assert shown == {"finance.retention_policy.changed"}  # how long the space keeps receipts: no money and no payee
    assert set(LEDGER_ACTIONS) <= actions
