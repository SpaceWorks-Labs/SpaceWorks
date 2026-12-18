"""EVT-FINISH-2 roles cell of the prize payout reversal (decisions 733, 1204, 1215, 1232).

A visitor is refused 401 `not_authenticated`; a plain space member with no standing on the event 404 `not_found`; a machine manager
(staff standing, no events action) 403 `permission_denied`. The refusals write nothing; the finance recorder's own reversal is the
home control (200) and writes the one reversal row.
"""
import pytest
from rest_framework.test import APIClient

from tests.events.prize_world_cx11a_a2 import paid, prize
from tests.events.route_helpers_cx11a_a2 import command, model, send
from tests.events.test_prize_switch_session_order_cx11a import encrypted_pii, prepared_world  # noqa: F401
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def test_a_prize_payout_reversal_refuses_a_visitor_a_member_and_a_machine_manager(encrypted_pii):  # noqa: F811
    from tests.account_split.sweep_g2_helpers import staff_user
    space, client, _foreign, rows = prepared_world(False, encrypted_pii)
    award, _share, _claim = prize(rows, claim=True)
    event = rows["event"]
    payout_id = paid(rows, award)["id"]
    kwargs = {"pk": event.pk, "payout_id": payout_id}
    body = command(0, reason="EF2 correction")
    payouts = model("HackathonPrizePayout").objects
    before = payouts.count()
    actors = {"anon": None, "member": staff_user(space, "ef2-pr-member", staff_role="custom"),
              "machine": staff_user(space, "ef2-pr-machine", staff_role="machine_manager")}
    expected = {"anon": (401, "not_authenticated"), "member": (404, "not_found"), "machine": (403, "permission_denied")}
    for who, user in actors.items():
        caller = APIClient()
        if user is not None:
            caller.force_authenticate(user)
        response = send(caller, "admin-prize-payouts-reverse", kwargs, body)
        assert response_pair(response) == expected[who], (who, response.data)
    assert payouts.count() == before
    home = send(client, "admin-prize-payouts-reverse", kwargs, body)
    assert response_pair(home) == (200, None), home.data
    assert payouts.count() == before + 1
