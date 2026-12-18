"""FIX-W7-MACH: decision 1190 items 2 and 5 (items 1, 3 and 4 are pinned by the gmach states sweeps).

(2) A finished machine-service job cannot be "queued now": 409 `service_invalid_transition`.
(5) The display routes check the switch BEFORE the body: a bad body on a switched-off space is the 404, not a 400.
"""
import pytest

from apps.machines.models import MachineServiceRequest
from tests.flows.sweep_tenancy_support_gmach import pair, send
from tests.flows.sweep_tenancy_world_gmach import worlds

pytestmark = pytest.mark.django_db
TERMINAL = ("completed", "collected", "uncollected", "rejected", "failed", "cancelled")


@pytest.mark.parametrize("state", TERMINAL)
def test_queue_now_refuses_a_job_in_a_terminal_status(state):
    _home, _foreign, tokens, client = worlds()
    pk = tokens["home:job"]
    row = MachineServiceRequest.objects.get(pk=pk)
    row.status = state
    row.save(update_fields=["status"])
    response = send(client, "admin-machine-job-queue-now", "POST", {"pk": pk}, {})
    assert pair(response) == (409, "service_invalid_transition")
    assert MachineServiceRequest.objects.get(pk=pk).status == state


@pytest.mark.parametrize("name,method,spec,bad_body,off_code", [
    ("admin-presence-displays", "POST", {"makerspace_id": "home_makerspace"}, {}, "not_found"),
    ("admin-presence-display-detail", "PATCH", {"makerspace_id": "home_makerspace", "pk": "home:screen"},
     {"rotation_seconds": "x"}, "not_found"),
    ("admin-presence-display-link", "POST", {"makerspace_id": "home_makerspace"}, {"rotation_seconds": "x"}, "not_found"),
    ("admin-presence-display-players", "PUT", {"makerspace_id": "home_makerspace", "pk": "home:screen"},
     {"player_ids": "x"}, "feature_disabled"),
])
def test_display_switch_is_checked_before_the_body(name, method, spec, bad_body, off_code):
    home, _foreign, tokens, client = worlds()
    ids = {param: tokens[token] for param, token in spec.items()}
    on = send(client, name, method, ids, bad_body)
    assert on.status_code == 400, (name, on.status_code)  # control: the body really is invalid with the switch on
    home.w.space.enabled_features = [f for f in home.w.space.enabled_features if f != "presence.public_display"]
    home.w.space.save(update_fields=["enabled_features"])
    off = send(client, name, method, ids, bad_body)
    assert pair(off) == (404, off_code), name
