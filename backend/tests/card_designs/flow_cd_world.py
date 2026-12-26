"""EVT-GAP-CD: one small world and a few probes shared by the card-design / ID-programme edit-flow tests.

Actors (decision 1094 role families): `sm` space manager (holds every card action), `inv` inventory manager
(STAFF standing, no card action: object routes answer 403), `mem` plain member (no staff standing: 404), `fsm` a manager
of another space (404, byte-identical to a missing id) and an anonymous client (401).
"""
from types import SimpleNamespace

from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.card_designs import resolution
from apps.makerspaces.models import MembershipPlan
from tests.l3_local.helpers import card_space, client, custom_staff, manager, member
from tests.modules.switch_matrix_object_helpers import response_pair

ABSENT = 2147483647
FEATURES = ("membership.id_programmes", "membership.staff_cards", "cards.photo_cutout", "events.id_cards",
            "membership.guest_passes", "membership.wallet_passes", "membership.card_numbering")


def build(slug, *, features=FEATURES):
    space = card_space(slug, features=features)
    other = card_space(f"{slug}-x", features=features)
    sm = manager(space)
    plan = MembershipPlan.objects.create(makerspace=space, name="Monthly")
    return SimpleNamespace(
        space=space, other=other, sm=sm, plan=plan,
        inv=custom_staff(space, ["inventory_manager"], "inv"),
        mem=member(space)[0], fsm=manager(other, "fsm"),
    )


def override(w):
    """A never-published per-plan override of the member-card design (the object most design routes edit)."""
    made = client(w.sm).post(f"/api/v1/admin/makerspaces/{w.space.pk}/card-designs", {"plan_id": w.plan.pk},
                             format="json")
    assert made.status_code == 201, made.content
    from apps.card_designs.models import CardDesign
    return CardDesign.objects.get(pk=made.json()["id"])


def send(actor, name, kwargs=None, body=None, method="post"):
    """`actor=None` is anonymous. Caches are cleared so a throttle never decides the answer."""
    cache.clear()
    api = APIClient() if actor is None else client(actor)
    return getattr(api, method)(reverse(name, kwargs=kwargs or {}), body or {}, format="json")


def pair(response):
    return response_pair(response)


def audit_count():
    return AuditLog.objects.count()


def assert_role_families(w, name, kwargs, *, body=None, method="post", absent_key="pk", staff=(403, "permission_denied"),
                         member=(404, "not_found"), compare_body=True):
    """Refused callers get the exact refusal, write nothing, and a foreign id is indistinguishable from a missing one."""
    before = audit_count()
    assert pair(send(w.inv, name, kwargs, body, method)) == staff
    assert pair(send(w.mem, name, kwargs, body, method)) == member
    assert pair(send(None, name, kwargs, body, method)) == (401, "not_authenticated")
    foreign = send(w.fsm, name, kwargs, body, method)
    gone = send(w.fsm, name, {**kwargs, absent_key: ABSENT}, body, method)
    assert pair(foreign) == (404, "not_found") and pair(gone) == (404, "not_found")
    if compare_body:
        assert foreign.json() == gone.json()
    assert audit_count() == before


def resolved_row(space, plan):
    return resolution.resolve(space.pk, "member_cards", plan_id=plan.pk)[1]


def assert_holder_isolation(w, name, kwargs, *, body=None, method="post", card=None):
    """A holder's own-card route: anyone but the holder (another member, a foreign manager, even this space's
    manager) gets the same 404 as a missing card id, anonymous gets 401, and nothing is written."""
    before = audit_count()
    for actor in (w.mem2, w.sm, w.inv, w.fsm):
        assert pair(send(actor, name, kwargs, body, method)) == (404, "not_found"), (name, actor)
    assert pair(send(None, name, kwargs, body, method)) == (401, "not_authenticated")
    gone = send(w.mem, name, {**kwargs, "card_id": ABSENT}, body, method)
    other = send(w.mem2, name, kwargs, body, method)
    assert pair(gone) == (404, "not_found") and gone.json() == other.json()
    assert audit_count() == before


def rich_world(slug):
    """The manager's space with one object of every card kind: member card, staff card, event ID card, programme card,
    template, photo batch and card job (the probe of run evtcd-1 built the same world)."""
    from django.utils import timezone

    from apps.card_designs import photo_batch, resolution, staff_card_services
    from apps.card_designs.default_templates import build as template
    from apps.card_designs.models import CardJob, CardTemplate
    from apps.events.models import EventIdCard, EventRegistration
    from apps.id_programmes import cards as programme_cards, services
    from apps.makerspaces.models import MakerspaceMembership
    from apps.organizations.models import Organization, OrganizationMakerspace
    from tests.l3_local.helpers import card_event, issue
    w = build(slug)
    w.mem2 = member(w.space, "member2")[0]
    w.mc = issue(w.space, MakerspaceMembership.objects.get(makerspace=w.space, user=w.mem), by=w.sm)
    w.sc = staff_card_services.issue(w.sm, MakerspaceMembership.staff_tracks.get(makerspace=w.space, user=w.sm))
    w.tpl = CardTemplate.objects.create(makerspace=w.space, name="T", stock="cr80-landscape", theme="light",
                                        document=template("bold", "member_cards"))
    w.batch = photo_batch.create(w.sm, w.space, "member_card", None, holders_consented=True, remove_backgrounds=False)
    w.job = CardJob.objects.create(makerspace=w.space, kind="bulk_sheet", scope="member_cards", requested_by=w.sm,
                                   idempotency_key="k1", total=0)
    w.org = Organization.objects.create(name=f"Org {slug}", slug=f"org-{slug}")
    OrganizationMakerspace.objects.create(organization=w.org, makerspace=w.space, relationship="owner")
    w.prog = services.create(w.sm, w.org, w.space, {"name": "Student ID"})
    services.update(w.sm, w.prog, {"status": "active", "registration_open": True})
    w.pc = programme_cards.add(w.sm, w.prog, name="A", email="a@example.com")
    w.event = card_event(w.space)
    reg = EventRegistration.objects.create(event=w.event, member=w.mem, name="M", email="m@e.com", phone="1234567890")
    w.ec = EventIdCard.objects.create(event=w.event, makerspace=w.space, registration=reg, person=w.mem,
                                      printed_name="M",  # as `id_cards.issue` stores it
                                      valid_until=timezone.now() + timezone.timedelta(days=2))
    resolution.get_or_create(w.space, "event_card", actor=w.sm, event=w.event)
    return w
