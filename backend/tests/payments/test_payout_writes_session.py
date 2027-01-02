"""Decision 2471: a staff write about prize money or an event's budget asks for the session its list asks for, before the
event, the switch or the body is looked at."""
from uuid import uuid4

import pytest
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.apiclients.models import ApiClient
from apps.events.judging import views_l21b, views_peoples_choice, views_prize
from apps.payments.models_event_budget import EventFinanceBudget
from apps.payments.views_finance import EventBudgetView
from tests.data_export.test_export_tokens_2458 import own_phone, staff_token
from tests.events.checkin_helpers import make_event
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import make_member

pytestmark = pytest.mark.django_db(transaction=True)
REFUSED = (403, "full_session_required")
MISSING = 987654321
VIEWS = [
    (views_l21b.PrizePayouts, {}), (views_l21b.PrizePayoutReverse, {"payout_id": MISSING}),
    (views_peoples_choice.PeoplesChoicePayouts, {}), (views_prize.AdminPrizeSplit, {"award_id": MISSING}),
    (views_prize.PrizeFulfil, {"award_id": MISSING}), (views_prize.PrizeForfeit, {"award_id": MISSING}),
    (views_prize.PrizeRecoveryResolve, {"outcome_id": MISSING}), (views_prize.PrizeClaimVerify, {"share_id": MISSING}),
]


def writes(space, event_id):
    event = f"/api/v1/admin/events/{event_id}/"
    yield from (("post", event + tail, {}) for tail in (
        "prize-payouts/", f"prize-payouts/{MISSING}/reverse/", "peoples-choice/payouts/", f"prize-awards/{MISSING}/split/",
        f"prize-awards/{MISSING}/fulfil/", f"prize-awards/{MISSING}/forfeit/", f"prize-outcomes/{MISSING}/resolve/",
        f"prize-shares/{MISSING}/verify/"))
    yield "put", f"/api/v1/admin/makerspace/{space.pk}/finance/events/{event_id}/budget", {"currency": "inr", "amount": "10.00"}


def pair(response):
    return response.status_code, (response.data or {}).get("code")


def test_tokens_and_a_phone_are_refused_and_the_browser_is_let_through(monkeypatch):
    space = live_space("payout-writes", MODULE_KEYS)
    manager, event = make_member("payout-writes-sm", space), make_event(space)
    clients = {kind: staff_token(kind, manager, space, monkeypatch) for kind in ("pat", "oauth")}
    clients["phone"] = own_phone(manager, space)
    for method, url, body in writes(space, event.pk):
        for kind, client in clients.items():
            answer = getattr(client, method)(url, body, format="json")
            assert pair(answer) == REFUSED, (kind, url, answer.data)
    assert not EventFinanceBudget.objects.exists()
    browser = member_client(manager, False)
    for method, url, body in writes(space, event.pk):
        answer = getattr(browser, method)(url, body, format="json")
        assert pair(answer) != REFUSED, (url, answer.data)
    assert EventFinanceBudget.objects.get().event_id == event.pk


@pytest.mark.parametrize("view, kwargs", VIEWS, ids=[view.__name__ for view, _ in VIEWS])
def test_an_api_client_is_refused_before_anything_is_looked_up(view, kwargs):
    person = make_member("payout-writes-client", live_space("payout-writes-client", MODULE_KEYS))
    request = APIRequestFactory().post("/", {"operation_id": str(uuid4())}, format="json")
    request.api_client = ApiClient(client_id="payout-writes", label="Payout writes")
    force_authenticate(request, user=person)
    assert pair(view.as_view()(request, pk=MISSING, **kwargs)) == REFUSED


def test_an_api_client_sets_no_budget():
    space = live_space("payout-writes-budget", MODULE_KEYS)
    request = APIRequestFactory().put("/", {"currency": "inr", "amount": "10.00"}, format="json")
    request.api_client = ApiClient(client_id="payout-writes", label="Payout writes")
    force_authenticate(request, user=make_member("payout-writes-b", space))
    assert pair(EventBudgetView.as_view()(request, makerspace_id=space.pk, event_id=make_event(space).pk)) == REFUSED
