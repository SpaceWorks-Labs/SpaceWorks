"""Decision 2434: a return entered on a screen that no longer shows the numbers is refused, not counted twice."""
import pytest
from rest_framework.test import APIClient

from apps.hardware_requests import workflow
from apps.hardware_requests.models import PublicToolLoan, ReplayCommand, ReturnEvent
from tests.hardware_requests.replay_helpers import envelope, execute, prepare, replay_env  # noqa: F401
from tests.return_helpers import make_issue_evidence, make_issued_request, make_product, make_return_evidence

pytestmark = pytest.mark.django_db


def _loan(env):
    loan = make_issued_request(env.space, env.user, [(make_product(env.space, name="Clamp"), 5)])
    return loan, loan.items.get()


def _send(env, loan, item, units, **extra):
    client = APIClient()
    client.force_authenticate(env.user)
    return client.post(f"/api/v1/admin/requests/{loan.pk}/return", {
        "evidence_id": make_return_evidence(env.space, env.user).pk, "box_code": loan.assigned_box.code,
        "remark": "Back", "resolutions": [{"item_id": item.pk, "returned": units}], **extra}, format="json")


def _returned(item):
    item.refresh_from_db()
    return item.returned_quantity


def test_a_form_showing_old_numbers_is_refused_and_a_current_one_is_recorded(replay_env):
    env = replay_env
    loan, item = _loan(env)
    assert _send(env, loan, item, 2, seen_outstanding=5).status_code == 200

    stale = _send(env, loan, item, 2, seen_outstanding=5)
    assert stale.data["code"] == "return_numbers_changed"
    assert "2 items were recorded, last by" in stale.data["detail"]
    assert ".." not in stale.data["detail"]
    assert _returned(item) == 2 and ReturnEvent.objects.filter(request=loan).count() == 1

    assert _send(env, loan, item, 2, seen_outstanding=3).status_code == 200
    assert _returned(item) == 4


def test_an_older_client_that_says_nothing_works_as_before(replay_env):
    env = replay_env
    loan, item = _loan(env)
    assert _send(env, loan, item, 2).status_code == 200
    assert _send(env, loan, item, 2).status_code == 200
    assert _returned(item) == 4


def test_a_queued_form_that_was_already_old_is_refused_and_shows_what_is_recorded(replay_env):
    env = replay_env
    loan, item = _loan(env)
    assert _send(env, loan, item, 2).status_code == 200
    queued = envelope(env, "reviewed_return", {
        "request_id": loan.pk, "box_code": loan.assigned_box.code, "remark": "Back", "kit_checklist": [],
        "resolutions": [{"item_id": item.pk, "returned": 2}], "seen_outstanding": 5})
    assert prepare(env, queued).status_code == 200

    response = execute(env, queued)
    assert response.data["code"] == "return_recorded_meanwhile"
    assert _returned(item) == 2
    staff = APIClient()
    staff.force_authenticate(env.user)
    shown = staff.get(f"/api/v1/admin/kiosk-replays/{ReplayCommand.objects.get().pk}/").data["recorded_meanwhile"]
    assert [row["quantity"] for row in shown] == [2]


def test_two_queued_parts_of_one_chain_each_say_what_they_showed(replay_env):
    env = replay_env
    loan, item = _loan(env)

    def part(units, seen, **overrides):
        return envelope(env, "reviewed_return", {
            "request_id": loan.pk, "box_code": loan.assigned_box.code, "remark": "Back", "kit_checklist": [],
            "resolutions": [{"item_id": item.pk, "returned": units}], "seen_outstanding": seen}, **overrides)

    first = part(1, 5)
    second = part(2, 4, aggregate_id=first["aggregate_id"], sequence=2,
                  predecessor_client_id=first["client_command_id"])
    assert prepare(env, first).status_code == prepare(env, second).status_code == 200
    assert execute(env, first).status_code == execute(env, second).status_code == 200
    assert _returned(item) == 3


def test_a_direct_loan_return_form_showing_old_numbers_is_refused(replay_env):
    env = replay_env
    loan, item = _loan(env)
    direct = PublicToolLoan.objects.create(
        makerspace=env.space, request=loan, requester=loan.requester,
        source=PublicToolLoan.Source.ADMIN_DIRECT, target_type="product", target_id=item.product_id, target_label="Clamp")
    client = APIClient()
    client.force_authenticate(env.user)

    def send(seen):
        return client.post(f"/api/v1/admin/direct-loans/{direct.pk}/return", {
            "evidence_id": make_return_evidence(env.space, env.user).pk, "notes": "Back", "allow_partial": True,
            "resolutions": [{"item_id": item.pk, "returned": 2}], "seen_outstanding": seen}, format="json")

    assert send(5).status_code == 200
    assert send(5).data["code"] == "return_numbers_changed"
    assert _returned(item) == 2


def test_a_queued_return_with_current_numbers_is_not_refused_for_its_time(replay_env):
    env = replay_env
    loan, item = _loan(env)
    assert _send(env, loan, item, 2).status_code == 200

    def queued(seen):
        return envelope(env, "reviewed_return", {
            "request_id": loan.pk, "box_code": loan.assigned_box.code, "remark": "Back", "kit_checklist": [],
            "resolutions": [{"item_id": item.pk, "returned": 1}], "seen_outstanding": seen})

    old, current = queued(5), queued(3)
    assert prepare(env, old).status_code == prepare(env, current).status_code == 200
    assert execute(env, current).status_code == 200
    assert execute(env, old).data["code"] == "return_recorded_meanwhile"
    assert _returned(item) == 3


def test_a_declared_loss_is_not_put_on_whoever_recorded_the_last_return(replay_env):
    env = replay_env
    loan = make_issued_request(env.space, env.user, [(make_product(env.space, name="Clamp"), 5),
                                                     (make_product(env.space, name="Saw"), 1)])
    item, other = loan.items.order_by("pk")
    loan.issue_evidence = make_issue_evidence(env.space, env.user)
    loan.save(update_fields=["issue_evidence"])
    assert _send(env, loan, item, 2).status_code == 200
    workflow.declare_lost(env.user, loan, reason="stolen", remark="Gone from the van", item_ids=[other.pk])

    detail = _send(env, loan, item, 1, seen_outstanding=4).data["detail"]
    assert detail.startswith("The numbers changed since you opened this.")
