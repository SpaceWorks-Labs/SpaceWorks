"""EVT-GAP-CD: role families + tenancy for the staff routes keyed by a card, a batch, a job or a settings page.

Answers pinned from the evtcd-1 probe and reviewed against each view's gate: most routes say 403 to staff without the
action and 404 to a plain member (593(1)); IsActiveStaff / event-organiser surfaces say 403 to a plain member too; a
manager of another space always gets the same 404 as for a missing id; platform routes are superadmin-only."""
import pytest

from apps.audit.models import AuditLog
from tests.card_designs.flow_cd_world import (ABSENT, assert_role_families, pair, rich_world, send)

pytestmark = pytest.mark.django_db
S403 = (403, "permission_denied")

# (route, method, url kwargs builder key, body, expected answer for a plain member, key replaced by a missing id)
CARD_ROUTES = [
    ("admin-member-card-photo", "post", "mc", {"content_type": "image/png"}, (404, "not_found")),
    ("admin-member-card-photo", "put", "mc", {}, (404, "not_found")),
    ("admin-member-card-photo-cutout", "post", "mc", {"consent": True}, (404, "not_found")),
    ("admin-member-card-photo-cutout", "patch", "mc", {"use": True}, (404, "not_found")),
    ("admin-member-card-photo-cutout", "delete", "mc", {}, (404, "not_found")),
    ("admin-staff-card-photo-cutout", "post", "sc", {"consent": True}, (404, "not_found")),
    ("admin-staff-card-photo-cutout", "patch", "sc", {"use": True}, (404, "not_found")),
    ("admin-staff-card-photo-cutout", "delete", "sc", {}, (404, "not_found")),
    ("admin-id-programme-card-photo", "post", "pc", {"content_type": "image/png"}, (404, "not_found")),
    ("admin-id-programme-card-photo", "put", "pc", {}, (404, "not_found")),
    ("admin-event-id-card-photo", "post", "ec", {"content_type": "image/png"}, S403),
    ("admin-event-id-card-photo", "put", "ec", {}, S403),
    ("admin-event-id-card-photo-cutout", "post", "ec", {"consent": True}, S403),
    ("admin-event-id-card-photo-cutout", "patch", "ec", {"use": True}, S403),
    ("admin-event-id-card-photo-cutout", "delete", "ec", {}, S403),
    ("admin-card-template", "patch", "tpl", {"name": "Renamed"}, (404, "not_found")),
    ("admin-card-template", "delete", "tpl", {}, (404, "not_found")),
    ("admin-card-template-duplicate", "post", "tpl", {}, (404, "not_found")),
]


@pytest.mark.parametrize("name,method,key,body,member", CARD_ROUTES, ids=[f"{r[0]}-{r[1]}" for r in CARD_ROUTES])
def test_card_keyed_routes_role_families_and_tenancy(name, method, key, body, member):
    w = rich_world("cdc-roles")
    # Event ID cards: `events.id_cards_views.organiser_card` uses get_object_or_404, so a missing id carries a longer
    # message than another space's id (same status and code). Events code is out of this lane's reach: see the xfail below.
    assert_role_families(w, name, {"pk": getattr(w, key).pk}, body=body, method=method, member=member,
                         compare_body=key != "ec")


@pytest.mark.xfail(strict=True, reason="events/id_cards_views.py organiser_card: get_object_or_404 leaks 'No EventIdCard matches'")
def test_event_id_card_missing_and_foreign_ids_have_identical_bodies():
    w = rich_world("cdc-ec-body")
    foreign = send(w.fsm, "admin-event-id-card-photo", {"pk": w.ec.pk}, {"content_type": "image/png"})
    gone = send(w.fsm, "admin-event-id-card-photo", {"pk": ABSENT}, {"content_type": "image/png"})
    assert foreign.json() == gone.json()


SPACE_STAFF_ROUTES = [  # IsActiveStaff / manage_makerspace surfaces: a plain member is refused 403, not hidden
    ("admin-image-adapter", "patch", {}, {}), ("admin-image-adapter-test", "post", {}, {}),
    ("admin-wallet-credentials", "patch", {}, {}), ("admin-guest-pass-scan", "post", {}, {}),
    ("admin-card-photo-batches", "post", {"kind": "member_card", "holders_consented": True}, {}),
    ("admin-card-photo-batch", "delete", {}, {"batch_id": "batch"}),
    ("admin-card-photo-batch-files", "post", {}, {"batch_id": "batch"}),
    ("admin-card-photo-batch-apply", "post", {}, {"batch_id": "batch"}),
    ("admin-card-photo-batch-item", "patch", {}, {"batch_id": "batch", "item_id": 1}),
]


@pytest.mark.parametrize("name,method,body,extra", SPACE_STAFF_ROUTES, ids=[f"{r[0]}-{r[1]}" for r in SPACE_STAFF_ROUTES])
def test_staff_only_space_routes_role_families_and_tenancy(name, method, body, extra):
    w = rich_world("cdc-staff")
    kwargs = {"makerspace_id": w.space.pk, **{k: (w.batch.pk if v == "batch" else v) for k, v in extra.items()}}
    assert_role_families(w, name, kwargs, body=body, method=method, absent_key="makerspace_id", member=S403)


PLATFORM_ROUTES = [("admin-platform-image-adapter", "patch"), ("admin-platform-image-adapter-test", "post"),
                   ("admin-platform-wallet-credentials", "patch")]


@pytest.mark.parametrize("name,method", PLATFORM_ROUTES, ids=[r[0] for r in PLATFORM_ROUTES])
def test_platform_routes_are_superadmin_only(name, method):
    w = rich_world("cdc-platform")
    before = AuditLog.objects.count()
    for actor in (w.sm, w.inv, w.mem, w.fsm):  # even a space manager is refused: the platform is not a tenant
        assert pair(send(actor, name, {}, {}, method)) == S403, actor
    assert pair(send(None, name, {}, {}, method)) == (401, "not_authenticated")
    assert AuditLog.objects.count() == before


def test_event_badge_design_role_needs_event_edit_authority_and_hides_foreign_events():
    w = rich_world("cdc-badge")
    kwargs = {"pk": w.event.pk, "role": "attendee"}
    assert_role_families(w, "admin-event-badge-design-role", kwargs, body={}, member=S403)


def test_only_the_requester_can_cancel_a_card_job_and_everyone_else_sees_it_as_missing():
    w = rich_world("cdc-job")
    before = AuditLog.objects.count()
    for actor in (w.inv, w.mem, w.fsm):
        assert pair(send(actor, "admin-card-job-cancel", {"pk": w.job.pk})) == (404, "not_found"), actor
    assert pair(send(None, "admin-card-job-cancel", {"pk": w.job.pk})) == (401, "not_authenticated")
    foreign, gone = (send(w.fsm, "admin-card-job-cancel", {"pk": pk}) for pk in (w.job.pk, ABSENT))
    assert foreign.json() == gone.json() and AuditLog.objects.count() == before
    w.job.refresh_from_db()
    assert w.job.state == "queued"
    assert pair(send(w.sm, "admin-card-job-cancel", {"pk": w.job.pk})) == (200, None)
    w.job.refresh_from_db()
    assert w.job.state == "cancelled"
    assert AuditLog.objects.filter(action="card_job.cancelled", makerspace=w.space).count() == 1


@pytest.mark.parametrize("state,changes", [("queued", True), ("running", True), ("succeeded", False),
                                           ("failed", False), ("cancelled", False)])
def test_cancel_by_job_state_only_changes_a_job_that_is_still_open(state, changes):
    from apps.card_designs.models import CardJob
    w = rich_world(f"cdc-cancel-{state}")
    CardJob.objects.filter(pk=w.job.pk).update(state=state, finished_at=None if changes else w.job.created_at)
    answer = send(w.sm, "admin-card-job-cancel", {"pk": w.job.pk})
    assert pair(answer) == (200, None)
    w.job.refresh_from_db()
    assert w.job.state == ("cancelled" if changes else state)
    audited = AuditLog.objects.filter(action="card_job.cancelled", makerspace=w.space).count()
    assert audited == (1 if changes else 0)


def test_organization_default_design_needs_card_authority_in_every_owned_space():
    w = rich_world("cdc-org")
    assert_role_families(w, "admin-organization-member-card-design", {"organization_id": w.org.pk}, body={},
                         absent_key="organization_id")
