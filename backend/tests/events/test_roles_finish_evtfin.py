"""EVT-FINISH roles cells (decisions 733, 1204, 1224): who may write an event context on a request or a direct loan.

Real objects (a pending request, and its direct-loan projection), the same exact answers on both URLs: no session 401
`not_authenticated`; a space member with no loan authority 404 `not_found` (no standing on the request, so the id is no oracle); a
machine manager, who has staff standing but no loan action, 403 `permission_denied`. A refusal writes no context row.
"""
import pytest
from rest_framework.test import APIClient

from apps.events.models_loan_context import EventLoanContext

pytestmark = pytest.mark.django_db


def _world(kind):
    from apps.hardware_requests.models import PublicToolLoan
    from tests.account_split.sweep_g2_helpers import staff_user
    from tests.events.test_loan_context_api import setup_context
    space, req, product, event, _api, request_url = setup_context()
    url = request_url
    if kind == "direct":
        loan = PublicToolLoan.objects.create(makerspace=space, request=req, requester=req.requester, source="admin_direct",
                                             target_type="direct", target_id=req.pk, target_label=product.name)
        url = f"/api/v1/admin/makerspace/{space.pk}/direct-loans/{loan.pk}/event-context"
    actors = {"anon": None, "member": staff_user(space, "efin-ctx-member", staff_role="custom"),
              "machine": staff_user(space, "efin-ctx-machine", staff_role="machine_manager")}
    return req, event, url, actors


@pytest.mark.parametrize("verb", ["put", "delete"])
@pytest.mark.parametrize("kind", ["request", "direct"])
def test_event_context_writes_refuse_a_visitor_a_plain_member_and_a_machine_manager(kind, verb):
    req, event, url, actors = _world(kind)
    body = {"event_id": event.pk, "participant_registration_id": None,
            "expected_generation": "00000000-0000-0000-0000-000000000000", "expected_revision": 0}
    expected = {"anon": (401, "not_authenticated"), "member": (404, "not_found"), "machine": (403, "permission_denied")}
    for who, user in actors.items():
        client = APIClient()
        if user is not None:
            client.force_authenticate(user)
        response = getattr(client, verb)(url, body, format="json")
        assert (response.status_code, response.data["code"]) == expected[who], (who, response.data)
    assert not EventLoanContext.objects.filter(request=req).exists()
