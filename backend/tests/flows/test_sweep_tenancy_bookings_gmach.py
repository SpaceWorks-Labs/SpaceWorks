"""GAP-MACH2 tenancy sweep: every id-addressed STAFF bookings route, foreign id vs missing id (decisions 1168/1150)."""
from datetime import timedelta

import pytest

from apps.bookings import storage
from apps.bookings.models import BookableSpace, Booking
from apps.bookings.models_gallery import BookableSpacePhoto
from apps.bookings.models_staff_grants import BookingSpaceStaffGrant
from apps.bookings.models_website import BookingResourcePage, BookingResourcePageAsset
from apps.bookings.services_broadcasts import compose
from apps.bookings.services_arrival import qr_value
from apps.bookings.services_departure import record_departure
from apps.bookings.services_staff_grants import create_invite
from apps.makerspaces import website_assets
from tests.bookings.route_support_cx11b_g1 import Route, world
from tests.flows.sweep_tenancy_support_gmach import prove_tenancy

pytestmark = pytest.mark.django_db
ROOM, BOOKING = {"pk": "foreign:room"}, {"pk": "foreign:booking"}
P = {"booking_id": "foreign:booking"}
CREDENTIAL = lambda w: {"credential": qr_value(w.booking)}  # noqa: E731  (the HOME booking's QR: valid only at the home room)
# (route name, METHOD, spec {url param: token}, request body) -- one row per matrix key.
CASES = [
    ("admin-bookable-space-booking-rules", "PATCH", ROOM, {"booking_lead_time_minutes": 90}),
    ("admin-bookable-space-clone", "POST", ROOM, {}),
    ("admin-bookable-space-deactivate", "POST", ROOM, {}),
    ("admin-bookable-space-image-delete", "DELETE", ROOM, None),
    ("admin-bookable-space-image-finalize", "POST", ROOM, {"object_key": "x.png"}),
    ("admin-bookable-space-image-presign", "POST", ROOM, {"filename": "a.png", "content_type": "image/png"}),
    ("admin-bookable-space-list-create", "POST", {"makerspace_id": "foreign_makerspace"}, {"name": "Room"}),
    ("admin-bookable-space-photo", "DELETE", {**ROOM, "photo_id": "foreign:photo"}, None),
    ("admin-bookable-space-photo", "PATCH", {**ROOM, "photo_id": "foreign:photo"}, {"caption": "c"}),
    ("admin-bookable-space-photo-order", "PUT", ROOM, {"order": []}),
    ("admin-bookable-space-photo-presign", "POST", ROOM, {"filename": "a.png", "content_type": "image/png"}),
    ("admin-bookable-space-photos", "POST", ROOM, {"object_key": "x.png", "caption": "c"}),
    ("admin-booking-approve", "POST", BOOKING, {}),
    ("admin-booking-arrival-confirm", "POST", ROOM, CREDENTIAL),
    ("admin-booking-arrival-depart", "POST", {**ROOM, **P}, {"outcome": "damaged", "remark": "r"}),
    ("admin-booking-arrival-resolve", "POST", ROOM, CREDENTIAL),
    ("admin-booking-arrival-reverse", "POST", {**ROOM, **P}, {}),
    ("admin-booking-broadcast-cancel", "POST", {**ROOM, "campaign_id": "foreign:campaign"}, {}),
    ("admin-booking-broadcast-queue", "POST", {**ROOM, "campaign_id": "foreign:campaign"}, {}),
    ("admin-booking-broadcasts", "POST", ROOM, {"subject": "s", "body": "b"}),
    ("admin-booking-cancel", "POST", BOOKING, {}),
    ("admin-booking-complete", "POST", BOOKING, {}),
    ("admin-booking-details-edit", "PATCH", BOOKING, {"note": "n"}),
    ("admin-booking-issue-resolve", "POST", {"pk": "foreign:issue"}, {"note": "n"}),
    ("admin-booking-no-show", "POST", BOOKING, {}),
    ("admin-booking-pass", "POST", {**ROOM, **P}, {}),
    ("admin-booking-pass-preview", "POST", ROOM, {}),
    ("admin-booking-pass-template", "PUT", ROOM, {}),
    ("admin-booking-reject", "POST", BOOKING, {"reason": "r"}),
    ("admin-booking-restore", "POST", BOOKING, {}),
    ("admin-booking-staff-grant-detail", "PATCH", {"pk": "foreign:grant"}, {"permissions": ["check_in"]}),
    ("admin-booking-staff-grant-revoke", "POST", {"pk": "foreign:grant"}, {}),
    ("admin-booking-staff-invite-revoke", "POST", {"pk": "foreign:invite"}, {}),
    ("admin-booking-staff-invites", "POST", ROOM, {"permissions": ["check_in"], "email": "a@example.test"}),
    ("admin-booking-time-edit", "POST", BOOKING, {}),
    ("admin-booking-website", "PUT", ROOM, {"revision": 1, "sections": []}),
    ("admin-booking-website-asset", "DELETE", {**ROOM, "asset_id": "foreign:asset"}, None),
    ("admin-booking-website-assets", "POST", ROOM, {}),
    ("admin-booking-website-release", "POST", ROOM, {"revision": 1, "released": True}),
    ("admin-recurring-bookings", "POST", ROOM, {}),
    ("admin-space-booking-list", "POST", ROOM, {}),
    ("admin-space-booking-quote", "POST", ROOM, {}),
    ("admin-space-organization-booking", "POST", ROOM, {}),
]


def _objects(w, tenant, room, actor, member, booking):
    now = w.now
    Booking.objects.filter(pk=booking.pk).update(starts_at=now - timedelta(minutes=5), ends_at=now + timedelta(minutes=55))
    booking.refresh_from_db()
    photo = BookableSpacePhoto.objects.create(space=room, object_key=storage.owned_prefix(room) + "p.png",
                                              caption="c", position=1, size_bytes=10, uploaded_by=actor)
    grant = BookingSpaceStaffGrant.objects.create(makerspace=tenant, space=room, user=member,
                                                  permissions=["edit_details"], granted_by=actor)
    invite, _ = create_invite(room, actor=actor, permissions=["check_in"], email=f"{tenant.slug}@example.test")
    record_departure(booking, actor=actor, outcome="damaged", remark="Retained broken handle")
    from apps.bookings.models_departure import BookingIssue
    issue = BookingIssue.objects.get(booking=booking)
    campaign = compose(room, actor, subject="s", body="b", window_start=w.start - timedelta(days=1),
                       window_end=w.start + timedelta(days=2), statuses=["confirmed"])
    page = BookingResourcePage.objects.create(space=room, released=True, revision=1)
    asset = BookingResourcePageAsset.objects.create(
        page=page, object_key=website_assets.prefix("bookings", tenant.pk, page.pk) + "seed.webp",
        size_bytes=10, alt_text="a")
    return {"room": room.pk, "booking": booking.pk, "photo": photo.pk, "grant": grant.pk, "invite": invite.pk,
            "issue": issue.pk, "campaign": campaign.pk, "asset": asset.pk}


@pytest.fixture
def tokens():
    w = world(Route("sweep"), False)
    foreign_room = BookableSpace.objects.get(makerspace=w.foreign_tenant)
    foreign_booking = Booking.objects.get(space=foreign_room)
    out = {"home_makerspace": w.tenant.pk, "foreign_makerspace": w.foreign_tenant.pk}
    for prefix, args in (("home", (w.tenant, w.room, w.actor, w.member, w.booking)),
                         ("foreign", (w.foreign_tenant, foreign_room, w.outsider, w.outsider, foreign_booking))):
        out.update({f"{prefix}:{k}": v for k, v in _objects(w, *args).items()})
    return w, out


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c[0]}-{c[1]}")
def test_foreign_id_and_missing_id_are_the_same_refusal_on_every_staff_bookings_route(case, tokens):
    w, ids = tokens
    name, method, spec, body = case
    prove_tenancy(w.client, name, method, spec, ids, body(w) if callable(body) else body)
