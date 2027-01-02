"""offline-423 F1: a queued handover is not recorded over one that staff entered while it waited."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.hardware_requests import kiosk_online_commands as online
from apps.hardware_requests.models import PublicToolLoan, ReplayCommand, ReturnEvent
from apps.makerspaces.station_operator_leases import issue_lease
from tests.events.checkin_helpers import make_member
from tests.hardware_requests.replay_helpers import envelope, execute, prepare, replay_env  # noqa: F401
from tests.return_helpers import make_issue_evidence, make_issued_request, make_product, make_return_evidence

pytestmark = pytest.mark.django_db


def _loan(env):
    loan = make_issued_request(env.space, env.user, [(make_product(env.space, name="Clamp"), 5)])
    return loan, loan.items.get()


def _part_return(env, loan, item, units, remark="Some back", **overrides):
    return envelope(env, "reviewed_return", {
        "request_id": loan.pk, "box_code": loan.assigned_box.code, "remark": remark,
        "resolutions": [{"item_id": item.pk, "returned": units}], "kit_checklist": []}, **overrides)


def _by_hand(env, loan, item, units):
    online.dispatch_validated(station=env.station, user=env.user, kind="reviewed_return", payload={
        "request_id": loan.pk, "box_code": loan.assigned_box.code, "remark": "Entered by hand",
        "resolutions": [{"item_id": item.pk, "returned": units, "damaged": 0, "missing": 0}], "kit_checklist": [],
        "evidence_id": make_return_evidence(env.space, env.user).pk})


def _new_shift(env):
    env.lease, token = issue_lease(station=env.station, credential=env.credential,
                                   session_id=env.lease.station_session_id,
                                   session_expires_at=env.lease.expires_at, user=env.user)
    env.headers["HTTP_X_KIOSK_OPERATOR_LEASE"] = token


def _returned(item):
    item.refresh_from_db()
    return item.returned_quantity


def test_a_return_entered_by_hand_meanwhile_is_not_recorded_twice(replay_env):
    env = replay_env
    loan, item = _loan(env)
    queued = _part_return(env, loan, item, 2)
    assert prepare(env, queued).status_code == 200
    _by_hand(env, loan, item, 2)

    assert execute(env, queued).data["code"] == "return_recorded_meanwhile"
    assert _returned(item) == 2 and ReturnEvent.objects.filter(request=loan).count() == 1
    failed = ReplayCommand.objects.get()
    assert failed.state == "failed" and failed.evidence_id is not None  # the photo stays with it

    staff = APIClient()  # not env.client: signing that one out drops the Station cookie
    staff.force_authenticate(env.user)
    shown = staff.get(f"/api/v1/admin/kiosk-replays/{failed.pk}/").data["recorded_meanwhile"]
    assert [(row["quantity"], bool(row["recorded_by"])) for row in shown] == [(2, True)]

    # "It is another part": captured again with a new shift after the hand entry, so it is recorded.
    _new_shift(env)
    another = _part_return(env, loan, item, 2, "Two more")
    assert prepare(env, another).status_code == 200
    assert execute(env, another).status_code == 200
    assert _returned(item) == 4 and ReturnEvent.objects.filter(request=loan).count() == 2


def test_a_device_clock_that_runs_fast_does_not_hide_a_hand_entry(replay_env):
    env = replay_env
    loan, item = _loan(env)
    fast = (timezone.now() + timedelta(minutes=4)).isoformat()
    queued = _part_return(env, loan, item, 2, client_created_at=fast)
    assert prepare(env, queued).status_code == 200
    _by_hand(env, loan, item, 2)

    assert execute(env, queued).data["code"] == "return_recorded_meanwhile"
    assert _returned(item) == 2


def test_two_queued_part_returns_of_one_chain_are_both_recorded(replay_env):
    env = replay_env
    loan, item = _loan(env)
    first = _part_return(env, loan, item, 1)
    second = _part_return(env, loan, item, 2, aggregate_id=first["aggregate_id"], sequence=2,
                          predecessor_client_id=first["client_command_id"])
    assert prepare(env, first).status_code == prepare(env, second).status_code == 200
    assert execute(env, first).status_code == 200
    assert execute(env, second).status_code == 200
    assert _returned(item) == 3


def test_a_queued_handout_is_refused_when_one_was_entered_meanwhile(replay_env, monkeypatch):
    env = replay_env
    borrower = make_member(env.space)
    monkeypatch.setattr("apps.presence.guest_guard.require_active_member_presence",
                        lambda *args: SimpleNamespace(membership=None, guest_pass=None))
    product = make_product(env.space, name="Chisel")
    payload = {"borrower_id": borrower.pk, "items": [{"product_id": product.pk, "quantity": 1}]}
    queued = envelope(env, "direct_handout", payload)
    assert prepare(env, queued).status_code == 200
    by_hand = make_issue_evidence(env.space, env.user)
    online.dispatch_validated(station=env.station, user=env.user, kind="direct_handout",
                              payload={**payload, "evidence_id": by_hand.pk})

    assert execute(env, queued).data["code"] == "handout_recorded_meanwhile"
    assert PublicToolLoan.objects.filter(requester=borrower).count() == 1
