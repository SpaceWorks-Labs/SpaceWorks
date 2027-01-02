"""Decision 2474: the requests hub lists and counts a money type only in the sessions that may open its own page."""
from types import SimpleNamespace

import pytest

from apps.operations.requests_hub import SOURCES
from tests.api_r2.session_clients import staff_client
from tests.events.checkin_helpers import client_for
from tests.payments.event_payouts.conftest import finance_bundle  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def _body(client, space, query=""):
    answer = client.get(f"/api/v1/admin/makerspace/{space.pk}/requests-hub{query}")
    assert answer.status_code == 200, answer.data
    return answer.json()


def _seen(body):
    return [row["key"] for row in body["types"]], {row["type"] for row in body["results"]}, body["total"]


@pytest.mark.parametrize("kind", ["phone", "pat", "oauth"])
def test_an_open_payout_is_listed_and_counted_in_the_browser_only(finance_bundle, monkeypatch, kind):  # noqa: F811
    space, actor = finance_bundle.space, finance_bundle.actor
    browser = client_for(actor)
    types, rows, total = _seen(_body(browser, space))
    assert "event_payout" in types and rows == {"event_payout"} and total == 1
    other = staff_client(kind, actor, space, monkeypatch)
    for query in ("", "?view=counts", f"?requester={finance_bundle.owner.pk}", "?q=Ordinary"):
        body = _body(other, space, query)
        assert "event_payout" not in _seen(body)[0]
        assert (body.get("results") or [], body["count"], body["total"]) == ([], 0, 0), query
        assert "Ordinary event" not in str(body)


def test_each_money_type_asks_as_its_own_page_does(monkeypatch):
    """Event payouts open in the browser only; travel support also on staff's own phone (decision 2472)."""
    from apps.accounts import native_session
    monkeypatch.setattr(native_session, "is_native_session", lambda user: user == "phone")
    asks = {source.key: source.session for source in SOURCES if source.session}
    requests = {"browser": SimpleNamespace(user="browser"), "phone": SimpleNamespace(user="phone"),
                "token": SimpleNamespace(user="browser", person_credential=object()),
                "client": SimpleNamespace(user=None, api_client=object())}
    allowed = {key: {name for name, request in requests.items() if session(request)} for key, session in asks.items()}
    assert allowed == {"event_payout": {"browser"}, "reimbursement_request": {"browser", "phone"},
                       "reimbursement_claim": {"browser", "phone"}}
