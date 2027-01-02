"""EVT-GAP-CD: staff photo and cut-out routes by the card state (active vs revoked). Pinned from probe evtcd-2."""
import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.card_designs import staff_card_services
from apps.events.models import EventIdCard
from apps.makerspaces import member_card_services
from tests.card_designs.flow_cd_world import pair, rich_world, send

pytestmark = pytest.mark.django_db
REVOKED = "A revoked card cannot take a new photo."


def _revoked_member(w):
    from apps.makerspaces.models import MakerspaceMembership
    from tests.l3_local.helpers import issue
    card = issue(w.space, MakerspaceMembership.objects.get(makerspace=w.space, user=w.mem2), by=w.sm)
    member_card_services.revoke_card(w.sm, card)
    return card


def test_staff_photo_upload_by_card_state():
    w = rich_world("cdas-photo")
    gone = _revoked_member(w)
    for name, live, closed in (("admin-member-card-photo", w.mc, gone), ("admin-event-id-card-photo", w.ec, None)):
        presign = send(w.sm, name, {"pk": live.pk}, {"content_type": "image/png"})
        assert pair(presign) == (201, None) and presign.json()["object_key"]
        missing = send(w.sm, name, {"pk": live.pk}, {}, "put")
        assert missing.status_code == 400 and {"object_key", "holder_consented"} <= set(missing.json())
        if closed is None:
            EventIdCard.objects.filter(pk=w.ec.pk).update(status="revoked", revoked_at=timezone.now())
            closed = live
        for method, body in (("post", {"content_type": "image/png"}), ("put", {})):
            refused = send(w.sm, name, {"pk": closed.pk}, body, method)
            assert pair(refused) == (400, "invalid") and refused.json()["detail"] == REVOKED
    assert not AuditLog.objects.filter(action="card.photo_set_by_staff").exists()


def test_cutout_routes_by_card_state():
    w = rich_world("cdas-cutout")
    gone = _revoked_member(w)
    for name, live in (("admin-member-card-photo-cutout", w.mc), ("admin-staff-card-photo-cutout", w.sc),
                       ("admin-event-id-card-photo-cutout", w.ec)):
        asked = send(w.sm, name, {"pk": live.pk}, {"consent": True})
        assert pair(asked) == (400, "invalid") and "Add a photo first" in asked.json()["detail"]
        no_use = send(w.sm, name, {"pk": live.pk}, {}, "patch")
        assert no_use.status_code == 400 and "use" in no_use.json()
        assert pair(send(w.sm, name, {"pk": live.pk}, {}, "delete")) == (404, "not_found")
    EventIdCard.objects.filter(pk=w.ec.pk).update(status="revoked", revoked_at=timezone.now())
    for name, closed in (("admin-member-card-photo-cutout", gone), ("admin-event-id-card-photo-cutout", w.ec)):
        for method, body in (("post", {"consent": True}), ("patch", {}), ("delete", {})):
            refused = send(w.sm, name, {"pk": closed.pk}, body, method)
            assert pair(refused) == (400, "invalid") and refused.json()["detail"] == REVOKED, (name, method)
    # Decision recorded: a staff card has no revoked gate on its cut-out routes; with no photo the answer is the same
    # "Add a photo first" for an active and a revoked card (the photo belongs to the member card).
    staff_card_services.revoke(w.sm, w.sc)
    after = send(w.sm, "admin-staff-card-photo-cutout", {"pk": w.sc.pk}, {"consent": True})
    assert pair(after) == (400, "invalid") and "Add a photo first" in after.json()["detail"]
