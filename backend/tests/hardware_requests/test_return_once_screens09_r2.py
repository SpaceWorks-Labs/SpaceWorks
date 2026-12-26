"""The same return sent twice is booked once, and the server decides it (screens-09-r2 F2, decision 2243)."""

from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from apps.audit.models import AuditLog
from apps.evidence.storage import EvidenceValidationResult
from apps.hardware_requests import direct_loan_return_details as details
from apps.hardware_requests import kiosk_online_commands as online
from apps.hardware_requests import return_workflow, workflow
from apps.hardware_requests.models import HardwareRequest, ReturnEvent
from apps.hardware_requests.workflow_errors import InvalidTransition


def _operation(**changed):
    values = {"notes": "ok", "qr_payload": "BOX", "capture_source": "", "allow_partial": True,
              "resolutions": [{"item_id": 5, "returned": 2}], "kit_checklist": [], **changed}
    return details.return_operation("key-1", **values)


def test_a_replay_is_answered_before_the_photo_or_the_state_is_looked_at(monkeypatch):
    prior = SimpleNamespace(direct_operation_digest=_operation()[1])
    asked = {}

    def find(**filters):
        asked.update(filters)
        return SimpleNamespace(first=lambda: prior)

    monkeypatch.setattr(details.ReturnEvent.objects, "filter", find)
    monkeypatch.setattr(return_workflow, "_return_evidence", lambda *_: pytest.fail("a new photo must not matter"))
    request, actor = HardwareRequest(pk=9, makerspace_id=3, status="returned"), object()
    request.refresh_from_db = lambda: None

    done = return_workflow.return_items(actor, request, 999, "ok", "BOX", [{"item_id": 5, "returned": 2}], [], operation_key="key-1")

    assert done is request and done.return_replayed is True
    assert (asked["makerspace_id"], asked["request_id"], asked["actor"]) == (3, 9, actor)
    with pytest.raises(InvalidTransition):
        return_workflow.return_items(actor, request, 999, "ok", "BOX", [{"item_id": 5, "returned": 3}], [], operation_key="key-1")


def test_the_kiosk_passes_the_key_to_returns_and_handouts_and_never_names_an_unused_photo(monkeypatch):
    seen, rows = [], []
    monkeypatch.setattr(online, "dispatch_validated", lambda *, station, user, kind, payload: (seen.append(payload), ({}, {}))[1])
    monkeypatch.setattr(online.audit, "record", lambda *args, **kwargs: rows.append(kwargs["meta"]))
    monkeypatch.setattr(online, "channel_meta", lambda lease, kind, **refs: refs)
    monkeypatch.setattr(online, "closing_receipt", lambda pk: nullcontext(SimpleNamespace(space=space)))
    space = SimpleNamespace(pk=3)
    station = SimpleNamespace(makerspace=space)
    for kind in ("reviewed_return", "direct_return", "reviewed_issue", "direct_handout"):
        online.execute(station=station, lease=None, user=None, kind=kind, payload={"a": 1}, operation_key="k")
    assert [row.get("operation_key") for row in seen] == ["k", "k", None, "k"]
    assert online._return_refs(SimpleNamespace(return_replayed=True), {"evidence_id": 4}) == {"replayed": True}
    assert online._return_refs(SimpleNamespace(), {"evidence_id": 4}) == {"evidence_id": 4}


@pytest.mark.django_db
def test_two_of_five_sent_twice_with_a_new_photo_stays_two(monkeypatch):
    from tests.return_helpers import make_issued_request, make_member, make_product, make_return_evidence, make_space

    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                        lambda *_: EvidenceValidationResult(size=77, content_type="image/png"))
    space = make_space("return-once")
    staff = make_member("return-once-sm", space)
    product = make_product(space, total_quantity=10, available_quantity=10)
    request = make_issued_request(space, staff, [(product, 5)])
    item = request.items.get()

    def send(quantity=2, key="key-1"):
        photo = make_return_evidence(space, staff)
        return workflow.return_items(staff, request, photo.pk, "ok", request.assigned_box.code,
                                     [{"item_id": item.pk, "returned": quantity, "damaged": 0, "missing": 0}],
                                     operation_key=key)

    send()
    send()
    item.refresh_from_db()
    product.refresh_from_db()
    assert (item.returned_quantity, product.available_quantity) == (2, 7)
    assert ReturnEvent.objects.filter(request=request).count() == 1
    assert AuditLog.objects.filter(action="request.partially_returned", target_id=str(request.pk)).count() == 1
    with pytest.raises(InvalidTransition):
        send(quantity=3)
    # Two more that really came back later carry their own key.
    send(key="key-2")
    item.refresh_from_db()
    assert item.returned_quantity == 4


@pytest.mark.django_db
def test_the_kiosk_route_books_a_repeated_return_once(settings, monkeypatch):
    from cryptography.fernet import Fernet
    from django.urls import reverse
    from tests.hardware_requests.test_kiosk_online import ORIGIN, kiosk_space, leased, make_staff
    from tests.return_helpers import make_issued_request, make_product, make_return_evidence

    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")
    settings.EVENT_STATION_PIN_PEPPER = "test-only-independent-station-pepper"
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                        lambda *_: EvidenceValidationResult(size=77, content_type="image/png"))
    space = kiosk_space("kiosk-return-once")
    staff = make_staff(space)
    client, token, headers, _station = leased(space, staff)
    request = make_issued_request(space, staff, [(make_product(space, name="Clamp"), 5)])
    item = request.items.get()
    for _ in range(2):
        response = client.post(
            reverse("kiosk-station-command-online", kwargs={"public_token": token}),
            {"version": 1, "kind": "reviewed_return", "payload": {
                "request_id": request.pk, "evidence_id": make_return_evidence(space, staff).pk, "remark": "ok",
                "box_code": request.assigned_box.code, "resolutions": [{"item_id": item.pk, "returned": 2}], "kit_checklist": []}},
            format="json", HTTP_IDEMPOTENCY_KEY="desk-key", **headers)
        assert response.status_code == 200, response.data
    item.refresh_from_db()
    assert item.returned_quantity == 2
    replayed = [row.meta.get("replayed") for row in AuditLog.objects.filter(action="kiosk.online_command_executed").order_by("pk")]
    assert replayed == [None, True]


# Decision 2282: the staff console's own route, as on the desk.

@pytest.mark.parametrize("status, key, recorded, answered", [
    ("returned", "key-1", True, True),    # the first try closed the loan and its answer was lost
    ("returned", "key-2", False, False),  # a new return of a closed loan is still refused by its state
    ("returned", "", False, False),
    ("issued", "key-1", False, True),
])
def test_the_staff_route_answers_a_repeat_of_the_return_that_closed_the_loan(monkeypatch, status, key, recorded, answered):
    from apps.hardware_requests import handover_views as views

    row, sent = HardwareRequest(pk=9, makerspace_id=3, status=status), {}
    monkeypatch.setattr(views, "_scoped_action_request", lambda *_: row)
    monkeypatch.setattr(views, "return_already_recorded", lambda subject, actor, given: recorded and given == "key-1")
    monkeypatch.setattr(views.workflow, "return_items", lambda *_, **kwargs: (sent.update(kwargs), row)[1])
    monkeypatch.setattr(views, "AdminRequestSerializer", lambda *_, **__: SimpleNamespace(data={}))
    request = SimpleNamespace(user=object(), headers={"Idempotency-Key": key} if key else {}, data={
        "evidence_id": 4, "remark": "ok", "box_code": "BOX", "resolutions": [{"item_id": 5, "returned": 2}]})
    post = views.ReturnRequestView().post
    if answered:
        assert post(request, 9).status_code == 200
        assert sent["operation_key"] == key
    else:
        with pytest.raises(InvalidTransition):
            post(request, 9)
        assert sent == {}


@pytest.mark.django_db
def test_the_staff_route_books_a_repeated_return_once(monkeypatch):
    from rest_framework.test import APIClient
    from tests.return_helpers import make_issued_request, make_member, make_product, make_return_evidence, make_space

    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                        lambda *_: EvidenceValidationResult(size=77, content_type="image/png"))
    space = make_space("staff-return-once")
    staff = make_member("staff-return-once-sm", space)
    request = make_issued_request(space, staff, [(make_product(space, total_quantity=10, available_quantity=10), 5)])
    item = request.items.get()
    client = APIClient()
    client.force_authenticate(staff)

    def send(quantity, key):
        return client.post(f"/api/v1/admin/requests/{request.pk}/return", {
            "evidence_id": make_return_evidence(space, staff).pk, "remark": "ok", "box_code": request.assigned_box.code,
            "resolutions": [{"item_id": item.pk, "returned": quantity}]}, format="json", HTTP_IDEMPOTENCY_KEY=key).status_code

    assert [send(2, "a"), send(2, "a"), send(3, "a")] == [200, 200, 409]
    item.refresh_from_db()
    assert item.returned_quantity == 2
    # The return that closes the loan is answered again too; anything new on the closed loan is refused.
    assert [send(3, "b"), send(3, "b"), send(1, "c")] == [200, 200, 409]
    item.refresh_from_db()
    assert item.returned_quantity == 5
    assert ReturnEvent.objects.filter(request=request).count() == 2


def test_a_repeated_kiosk_handout_is_one_loan_and_names_the_photo_it_holds(monkeypatch):
    loan = SimpleNamespace(pk=7, request_id=9, request=SimpleNamespace(issue_evidence_id=4))
    seen = {}
    monkeypatch.setattr(online.direct_loan_workflow, "issue_direct_loan", lambda *_, **kwargs: (seen.update(kwargs), loan)[1])
    monkeypatch.setattr(online, "DirectLoanSerializer", lambda _, **__: SimpleNamespace(data={}))
    monkeypatch.setattr("apps.hardware_requests.direct_loan_views._borrower_for_makerspace", lambda *_: object())
    _, refs = online._direct_handout(object(), object(), {"borrower_id": 1, "evidence_id": 8, "operation_key": "k"})
    assert seen["idempotency_key"] == "k"
    assert refs == {"loan_id": 7, "request_id": 9, "evidence_id": 4}
