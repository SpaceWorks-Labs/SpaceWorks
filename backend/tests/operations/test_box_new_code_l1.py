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
