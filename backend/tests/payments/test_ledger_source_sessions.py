"""The finance ledger repeats money that other workflows recorded. Such an entry shows in the session that the workflow's
own screen asks for, totals say how many entries they leave out, and a workflow with an undo of its own is undone there
(decisions 2471 and 2472)."""
import ast
from decimal import Decimal
from pathlib import Path

import pytest
from django.utils import timezone

from apps.payments import ledger_api, ledger_sources
from apps.payments.models_ledger_entries import LedgerEntry
from tests.api_r2.test_writes_ask_like_reads import ANYONE, BROWSER, NO_TOKEN, _asks
from tests.data_export.test_export_tokens_2458 import own_phone, staff_token
from tests.events.checkin_helpers import make_event
from tests.hackmoney_local.prize_helpers import pay, winning_award
from tests.l21b_local.test_money_and_switches import command, payouts, world  # noqa: F401
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import make_member
from tests.stage4.helpers import bearer_client

APPS = Path(ledger_api.__file__).resolve().parents[1]
PRIZE, TRIP, NEW = "events.prize_payout", "events.reimbursement_direct_booking", "events.something_new"
#: One entry per source; the amounts add up differently for every session.
AMOUNTS = {"manual": 1, "procurement.to_buy": 2, "repairs.payout": 4, TRIP: 8, PRIZE: 16, "events.prize_recovery": 32, NEW: 64}
OPEN = {"manual", "procurement.to_buy", "repairs.payout"}
SEEN = {"browser": set(AMOUNTS), "phone": OPEN | {TRIP}, "pat": OPEN, "oauth": OPEN}
#: The screen of each workflow that writes the ledger.
SCREENS = {
    PRIZE: "/admin/events/{id}/prize-payouts/", "events.prize_recovery": "/admin/events/{id}/prize-outcomes/",
    TRIP: "/admin/events/{id}/reimbursements/requests/", "procurement.to_buy": "/procurement/to-buy/{id}",
    "repairs.payout": "/admin/issues/{id}", "maintenance.log": "/admin/makerspaces/{makerspace_id}/machines/{machine_id}/maintenance/logs/",
    "maintenance.subject_log": "/admin/makerspaces/{makerspace_id}/subject-maintenance",
}
NO_SCREEN = {"manual", "cash_handover"}  # recorded and shown in the finance ledger itself


@pytest.fixture
def ledger(request, monkeypatch):
    """(session) -> (client, base address, event, entries by source)"""
    def build(session):
        space = live_space(f"ledger-source-{session}", MODULE_KEYS)
        manager, event = make_member(f"ledger-source-{session}-sm", space), make_event(space)
        entries = {kind: ledger_api.record_expense(
            space, "events", None, amount, "inr", "upi", kind, None, kind, "" if kind == "manual" else "1", manager,
            entry_date=timezone.localdate(), event=event) for kind, amount in AMOUNTS.items()}
        browser = bearer_client(manager)
        client = {"browser": lambda: browser, "phone": lambda: own_phone(manager, space)}.get(
            session, lambda: staff_token(session, manager, space, monkeypatch))()
        return client, f"/api/v1/admin/makerspace/{space.pk}/", event, entries
    return build


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("session", SEEN)
def test_an_entry_shows_in_the_session_of_its_workflow(session, ledger):
    client, base, event, entries = ledger(session)
    seen, hidden = SEEN[session], len(AMOUNTS) - len(SEEN[session])
    for filters in ("", "?domain=events", f"?event={event.pk}&kind=expense", "?include_void=false"):
        listed = client.get(f"{base}finance/entries{filters}")
        assert listed.status_code == 200, listed.data
        assert {row["source_kind"] for row in listed.data["results"]} == seen
        assert (listed.data["count"], listed.data["browser_only_entries"]) == (len(seen), hidden)
    for kind, entry in entries.items():
        url = f"{base}finance/entries/{entry.pk}"
        answers = [client.get(url), client.get(f"{url}/receipt-url"), client.post(f"{url}/void", {"reason": "Twice"}, format="json")]
        found = [(answer.status_code, answer.data.get("code")) for answer in answers]
        entry.refresh_from_db()
        if kind not in seen:
            assert found == [(403, "full_session_required")] * 3, kind
        elif kind in ledger_sources.UNDO:
            assert found == [(200, None), (404, "receipt_missing"), (409, "ledger_entry_undone_elsewhere")], kind
            tab = ledger_sources.UNDO[kind][0]
            assert answers[2].data["undo_path"] == answers[0].data["undo_path"] == f"/admin/events?event={event.pk}&eventTab={tab}"
        else:
            assert found == [(200, None), (404, "receipt_missing"), (200, None)] and answers[0].data["undo_path"] == "", kind
        assert (entry.voided_at is not None) == (kind in seen and kind not in ledger_sources.UNDO)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("session", SEEN)
def test_a_total_leaves_out_what_it_does_not_show_and_says_so(session, ledger):
    client, base, _event, _entries = ledger(session)
    total, hidden = Decimal(sum(AMOUNTS[kind] for kind in SEEN[session])), len(AMOUNTS) - len(SEEN[session])
    summary = client.get(f"{base}finance/summary")
    assert summary.status_code == 200, summary.data
    (row,) = summary.data["rows"]
    assert (Decimal(row["expenses"]), summary.data["browser_only_entries"]) == (total, hidden)
    assert ("net" in row, "money_out" in row) == (session == "browser",) * 2
    overview = client.get(f"{base}area-overview/finance")
    assert overview.status_code == 200, overview.data
    (money,) = overview.data["totals"]["finance"]
    assert (Decimal(money["expenses"]), overview.data["browser_only_entries"]) == (total, hidden)
    assert overview.data["totals"]["count"] == len(SEEN[session])


@pytest.mark.parametrize("source", sorted(set(SCREENS)))
def test_a_source_is_open_to_the_sessions_of_its_own_screen(source):
    needed = (ANYONE if source in ledger_sources.OPEN_SOURCES else
              NO_TOKEN if source in ledger_sources.OWN_DEVICE_SOURCES else BROWSER)
    assert _asks("GET", "/api/v1" + SCREENS[source]) == needed


def _calls(name):
    """(file, call, tree) of every call of ``ledger_api.<name>`` in the app code, showcase data aside."""
    for path in APPS.rglob("*.py"):
        text = path.read_text(encoding="utf8")
        if "ledger_api" in text and "_showcase" not in path.name and path.name != "ledger_api.py":
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) == name:
                    yield path, node, tree


def _constants(tree):
    return {getattr(node.targets[0], "id", ""): node.value.value for node in tree.body
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)}


def test_every_workflow_that_writes_the_ledger_has_a_screen_here():
    """A new source is shown in the browser only until it is compared with its own screen."""
    sources = set()
    for name in ("record_expense", "record_receipt"):
        for path, call, tree in _calls(name):
            value = call.args[8]
            named = _constants(tree)
            if isinstance(value, ast.Name) and value.id == "source_kind":  # handed through by `maintenance.ledger.post_cost`
                sources |= {text for key, text in named.items() if key.startswith("SOURCE_")}
            else:
                constant = value.value if isinstance(value, ast.Constant) else named.get(getattr(value, "id", getattr(value, "attr", "")), PRIZE)
                sources.add(constant)
    assert sources - {"manual"} | NO_SCREEN == set(SCREENS) | NO_SCREEN
    assert ledger_sources.OPEN_SOURCES | ledger_sources.OWN_DEVICE_SOURCES <= set(SCREENS) | NO_SCREEN


def test_every_workflow_that_voids_its_entry_has_its_undo_named():
    undone = {_constants(tree)["SOURCE_KIND"] for path, _call, tree in _calls("void") if path.name != "views_ledger.py"}
    assert undone == set(ledger_sources.UNDO)


@pytest.mark.django_db
def test_a_payout_whose_entry_is_already_void_can_be_reversed_and_paid_again(world):  # noqa: F811
    award, _members = winning_award(world, second_member=False)
    row = pay(world, award)
    entry = LedgerEntry.objects.get(pk=row["ledger_entry_id"])
    ledger_api.void(entry, world.manager, "Voided on its own")
    reversal = payouts.reverse_payout(world.event.pk, row["id"], actor=world.manager, data=command(0, reason="Wrong account"))
    entry.refresh_from_db()
    assert (reversal["kind"], entry.void_reason) == ("reversal", "Voided on its own")
    again = pay(world, award)
    assert LedgerEntry.objects.get(pk=again["ledger_entry_id"]).voided_at is None
