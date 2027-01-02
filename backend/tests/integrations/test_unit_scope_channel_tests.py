"""unit-scope-wider-3 r4 F2 and F3: tests to the shared room, and the delivery list, for staff limited to one unit."""
from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest
from django.http import Http404

from apps.accounts import rbac
from apps.integrations import notification_api_delivery as delivery
from apps.integrations.models_destinations import NotificationDestination
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, limits, refused  # noqa: F401
from tests.fixed_roles.helpers import staff_account
from tests.notifications_contract.conftest import contract  # noqa: F401
from tests.return_helpers import authenticated_client
from tests.unit_scope_helpers import confine, refused as refused_response, units

MANAGE = rbac.Action.MANAGE_MAKERSPACE


@pytest.fixture
def view(monkeypatch):
    """The real handler, with the space found and nothing configured in it."""
    monkeypatch.setattr(delivery, "contract_space", lambda *a, **k: SPACE)
    monkeypatch.setattr(delivery, "sending_allowed", lambda: True)
    monkeypatch.setattr(delivery.outbound_names, "require_window", lambda *a: None)
    monkeypatch.setattr(delivery, "policy_rows", lambda model, space: model.objects.none())
    monkeypatch.setattr(delivery, "tenant_write", lambda *a: nullcontext())

    def post(body):
        return delivery.ContractTestView.post.__wrapped__(
            delivery.ContractTestView(), NS(user=ACTOR, data=body), SPACE.pk)
    return post


def test_a_test_to_the_room_needs_the_whole_space_and_one_to_yourself_does_not(view, limits):  # noqa: F811
    room, own = {"channel": "telegram", "room_id": 5}, {"channel": "telegram", "endpoint_id": 5}
    limits.narrow = {MANAGE}
    assert refused(view, room)
    with pytest.raises(Http404):  # past the question: there is no such channel here
        view(own)
    limits.narrow = set()
    with pytest.raises(Http404):
        view(room)


@pytest.mark.parametrize("manager,limited,own_only", [(True, False, False), (True, True, True), (False, False, True)])
def test_who_reads_only_their_own_deliveries(manager, limited, own_only, limits, monkeypatch):  # noqa: F811
    asked = []

    class Rows:
        def select_related(self, *a):
            return self

        def filter(self, **kwargs):
            asked.append(kwargs)
            return self

        def order_by(self, *a):
            return []
    monkeypatch.setattr(delivery, "contract_space", lambda *a, **k: SPACE)
    monkeypatch.setattr(delivery, "policy_rows", lambda *a: Rows())
    monkeypatch.setattr(rbac, "is_space_manager_identity", lambda *a: manager)
    monkeypatch.setattr(delivery.PageNumberPagination, "paginate_queryset", lambda self, rows, *a, **k: rows)
    monkeypatch.setattr(delivery.PageNumberPagination, "get_paginated_response", lambda self, data: data)
    limits.narrow = {MANAGE} if limited else set()
    delivery.ContractDeliveryListView().get(NS(user=ACTOR), SPACE.pk)
    assert asked == ([{"envelope__recipient": ACTOR}] if own_only else [])


@pytest.mark.django_db(transaction=True)
def test_a_limited_manager_sends_nothing_to_the_room_and_sees_only_their_own_deliveries(contract):  # noqa: F811
    case, space = contract, contract.space
    case.config.room_enabled = True
    case.config.save(update_fields=["room_enabled"])
    room = NotificationDestination.objects.create(makerspace=space, channel="telegram", label="Everybody",
                                                 telegram_chat_id="-100200")
    lead, boss = staff_account(space, "tests-lead"), staff_account(space, "tests-boss")
    confine(space, lead, units(space)[0])
    api, whole = authenticated_client(lead), authenticated_client(boss)
    base = f"/api/v1/integrations/makerspace/{space.pk}"
    sent = []
    case.fake.test = lambda target: sent.append(target) or delivery.ProviderResult(True)
    body = {"channel": "telegram", "room_id": room.pk}
    assert refused_response(api.post(base + "/channels-test", body, format="json")) and sent == []
    answer = whole.post(base + "/channels-test", body, format="json")
    assert answer.status_code == 200, answer.data
    assert sent == [room]

    case.envelope()  # to a member who is in no unit of the lead
    assert whole.get(base + "/personal/deliveries").data["count"] >= 1
    assert api.get(base + "/personal/deliveries").data["count"] == 0
