"""journeys-leads-2 L1: a box whose code was revoked gets a new one; the old code stays revoked and says so."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import Box, QrCode
from apps.boxes.serializers import CreateToolQrSerializer

pytestmark = [pytest.mark.area_inventory, pytest.mark.area_qr_management]

SAYS_REVOKED = "This label was revoked and no longer works. Scan the new label, or print one under QR labels."


@pytest.mark.parametrize("target, valid", [
    ({"box_id": 3}, True), ({"asset_id": 3}, True), ({}, False), ({"box_id": 3, "product_id": 4}, False),
])
def test_a_label_is_for_exactly_one_thing_and_a_box_is_one(target, valid):
    assert CreateToolQrSerializer(data={"makerspace_id": 1, **target}).is_valid() is valid


@pytest.fixture
def boxed(db):
    from tests.modules.switch_matrix_object_helpers import object_world
    space, client, _ = object_world(False)
    box = Box.objects.create(makerspace=space, label="Red bin")
    qr = QrCode.objects.create(makerspace=space, payload=box.code, target_type="box", target_id=box.pk)
    return space, client, box, qr


def _new_code(client, space, box):
    return client.post(reverse("qr-tools"), {"makerspace_id": space.pk, "box_id": box.pk}, format="json")


def _scan(client, space, payload):
    return client.post(reverse("qr-resolve"), {"makerspace_id": space.pk, "payload": payload}, format="json")


def test_a_revoked_box_gets_a_new_code_that_every_screen_uses(boxed):
    space, client, box, old = boxed
    stamp = box.updated_at
    assert client.post(reverse("qr-revoke", args=[old.pk])).status_code == 200

    response = _new_code(client, space, box)
    assert response.status_code == 201, response.content
    box.refresh_from_db()
    assert response.data["payload"] == box.code != old.payload  # the handover finds a box by Box.code
    assert box.updated_at == stamp
    assert AuditLog.objects.get(action="qr.box_recoded").meta == {"qr_id": response.data["id"]}
    assert _scan(client, space, box.code).data["target"]["id"] == box.pk

    old.refresh_from_db()
    assert old.status == "revoked"
    refused = _scan(client, space, old.payload)
    assert (refused.status_code, refused.data["code"], refused.data["detail"]) == (404, "qr_revoked", SAYS_REVOKED)


def test_a_working_code_is_kept(boxed):
    space, client, box, qr = boxed
    assert _new_code(client, space, box).data["id"] == qr.pk
    assert not AuditLog.objects.filter(action="qr.box_recoded").exists()


def test_a_box_from_before_label_rows_keeps_the_code_on_its_label(boxed):
    space, client, _box, _qr = boxed
    box = Box.objects.create(makerspace=space, label="Old bin")
    assert _new_code(client, space, box).data["payload"] == box.code


def test_a_box_of_another_space_and_a_missing_right_are_refused(boxed):
    from tests.return_helpers import make_space
    space, client, box, qr = boxed
    foreign = Box.objects.create(makerspace=make_space("l1-foreign"), label="Theirs")
    assert _new_code(client, space, foreign).status_code == 404
    client.logout()
    client.force_authenticate(user=None)
    assert _new_code(client, space, box).status_code in (401, 403)


def test_the_handover_says_that_the_old_label_was_revoked(boxed):
    from apps.hardware_requests.handover_boxes import unmatched_box_text
    space, client, box, old = boxed
    client.post(reverse("qr-revoke", args=[old.pk]))
    _new_code(client, space, box)
    assert unmatched_box_text(space.pk, old.payload, "other") == SAYS_REVOKED
    assert unmatched_box_text(space.pk, "never-printed", "other") == "other"


@pytest.fixture
def lent(db, monkeypatch):
    from unittest.mock import Mock

    from tests.return_helpers import authenticated_client, make_member, make_product, make_space
    monkeypatch.setattr("apps.evidence.storage.object_exists", Mock(return_value=True))
    space = make_space("l1-lent")
    actor = make_member("l1-lent-staff", space)
    box = Box.objects.create(makerspace=space, label="Blue bin")
    old = QrCode.objects.create(makerspace=space, payload=box.code, target_type="box", target_id=box.pk)
    return space, actor, authenticated_client(actor), box, old, make_product(space)


def _replace_label(client, space, box, old):
    assert client.post(reverse("qr-revoke", args=[old.pk])).status_code == 200
    assert _new_code(client, space, box).status_code == 201
    box.refresh_from_db()


def _return_with(client, row, evidence, code):
    from tests.return_helpers import return_payload, return_url
    return client.post(return_url(row), return_payload(row, evidence, box_code=code), format="json")


def test_a_new_code_while_the_box_is_in_an_accepted_request(lent):
    """r3 F4: the request holds the box, not the code; it is issued and returned with the new one."""
    from apps.hardware_requests import workflow
    from apps.hardware_requests.workflow_errors import BoxValidationError
    from tests.accounts.account_factories import make_membership
    from tests.return_helpers import make_accepted_request, make_issue_evidence, make_return_evidence
    space, actor, client, box, old, product = lent
    product.available_quantity, product.reserved_quantity = 9, 1
    product.save()
    row = make_accepted_request(space, product, 1)
    make_membership(row.requester, space)
    row = workflow.assign_box(actor, row, box.code)
    _replace_label(client, space, box, old)
    row.refresh_from_db()
    assert row.assigned_box_id == box.pk
    with pytest.raises(BoxValidationError) as refused:
        workflow.assign_box(actor, row, old.payload)
    assert (str(refused.value), refused.value.replay_code) == (SAYS_REVOKED, "qr_revoked")
    row = workflow.assign_box(actor, row, box.code)
    row = workflow.issue_request(actor, row, make_issue_evidence(space, actor).pk)
    assert row.status == "issued"
    assert _return_with(client, row, make_return_evidence(space, actor), box.code).status_code == 200


def test_a_new_code_while_the_box_is_out(lent):
    """r3 F4: a return with the old label is refused with the reason; the same return goes through with the new one."""
    from apps.hardware_requests import workflow
    from apps.hardware_requests.models import HardwareRequest
    from apps.hardware_requests.workflow_errors import ReturnValidationError
    from tests.return_helpers import make_issued_request, make_return_evidence, return_payload
    space, actor, client, box, old, product = lent
    row = make_issued_request(space, actor, [(product, 1)])
    HardwareRequest.objects.filter(pk=row.pk).update(assigned_box=box)
    row.refresh_from_db()
    _replace_label(client, space, box, old)
    evidence = make_return_evidence(space, actor)
    refused = _return_with(client, row, evidence, old.payload)
    assert (refused.status_code, refused.data["detail"]) == (400, SAYS_REVOKED)
    with pytest.raises(ReturnValidationError) as reason:
        body = return_payload(row, evidence, box_code=old.payload)
        workflow.return_items(actor, row, evidence.pk, body["remark"], old.payload, body["resolutions"])
    assert reason.value.replay_code == "qr_revoked"
    assert _return_with(client, row, evidence, box.code).status_code == 200
    row.refresh_from_db()
    assert row.status == "returned"
