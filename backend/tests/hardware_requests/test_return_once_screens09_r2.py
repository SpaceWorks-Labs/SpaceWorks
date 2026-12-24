"""The same return sent twice is booked once, and the server decides it (screens-09-r2 F2, decision 2243)."""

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


def test_the_kiosk_passes_the_key_to_returns_only_and_never_names_an_unused_photo(monkeypatch):
    seen, rows = [], []
    monkeypatch.setattr(online, "dispatch_validated", lambda *, station, user, kind, payload: (seen.append(payload), ({}, {}))[1])
    monkeypatch.setattr(online.audit, "record", lambda *args, **kwargs: rows.append(kwargs["meta"]))
    monkeypatch.setattr(online, "channel_meta", lambda lease, kind, **refs: refs)
    station = SimpleNamespace(makerspace=object())
    for kind in ("reviewed_return", "direct_return", "reviewed_issue"):
        online.execute(station=station, lease=None, user=None, kind=kind, payload={"a": 1}, operation_key="k")
    assert [row.get("operation_key") for row in seen] == ["k", "k", None]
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
                                     [{"item_id": item.pk, "returned": quantity}], operation_key=key)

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
