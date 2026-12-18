"""D07 inventory lane B, fifth shard (census CEN-BF resume): member-world state hooks for the empty-result witnesses.

`PRESEED` hooks run only in the lane's member world (`test_inv_lane_b_01_D07`); each returns at once for an operation outside its
route set. Imports are lazy (no database at import)."""


def _name(operation):
    return operation.bare_name.split(":")[-1]


def own_inbox_row(operation, home, fixture):
    """The notification inbox families list is the families the CALLER actually receives: one real inbox row addressed to the member
    (the shape of `generated_service_setup_census_D09.inbox_row`), with the member inbox switched on."""
    if _name(operation) != "inbox-families":
        return
    from uuid import uuid4
    from apps.makerspaces.models import Makerspace
    from apps.notifications.models_inbox import NotificationInboxRow
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    space = home.space
    features = sorted({*space.enabled_features, "notifications.member_inbox"})
    Makerspace.objects.filter(pk=space.pk).update(enabled_features=features)
    space.enabled_features = features
    with boundary_tenant_write(space.pk):
        row = NotificationInboxRow.objects.filter(makerspace=space, user=home.actor, event="census.row").first() or \
            NotificationInboxRow.objects.create(makerspace=space, user=home.actor, feature="requests", event="census.row",
                                                event_key=uuid4(), audience="member", title="D07 lane B notice", summary="")
    home.objects[NotificationInboxRow._meta.label] = row
    seen = NotificationInboxRow.objects.filter(makerspace=space, user=home.actor).count()
    assert seen, ("D07 lane B: the member has no inbox row after the writer", space.pk, home.actor.pk)


def machine_use_registration(operation, home, fixture):
    """The machine-use picker lists the events the member may act for (`machine_use_eligibility.eligible_events`): a REGISTERED
    participant of the open home event is one."""
    if _name(operation) != "member-machine-use-events":
        return
    from apps.events.models import Event, EventRegistration
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    from tests.events.checkin_helpers import register
    event = local_row(Event, home)
    with boundary_tenant_write(home.space.pk):
        EventRegistration.objects.filter(event=event, member=home.actor).first() or register(event, home.actor, status="registered")
    from apps.events.machine_use_eligibility import eligible_events
    assert eligible_events(home.actor, home.space).filter(pk=event.pk).exists(), (
        "D07 lane B: the registered member is not eligible for machine use", event.status, event.pk, home.space.enabled_modules)


def own_crew_signup(operation, home, fixture):
    """The crew withdraw acts on the caller's OWN live crew row (`views_crew.CrewWithdrawView`): the member signs up through the real crew
    route first (the crew link was opened by `staff_seeded_programme`, shard 02)."""
    if _name(operation) != "events-programme-member-crew-withdraw":
        return
    from django.urls import reverse
    response = fixture.clients["browser"].post(
        reverse("events-programme-member-crew-signup", kwargs={"pk": home.objects["event"].pk}),
        {"crew_role": "", "dietary": "", "notes": "", "show_publicly": False}, format="json")
    assert response.status_code == 201, ("D07 lane B: crew signup", response.status_code, getattr(response, "data", None))


COLLABORATIVE = "member-collaborative-event-register"


def collaborative_event(operation, world):
    """BUILDER: the collaborative registration route addresses a PUBLISHED, not-yet-ended event of a space whose events module is on
    (`views_member_events._collaborative_events`: the host arm), so the home event is that event; its id is the `pk` binding."""
    if _name(operation) != COLLABORATIVE:
        return {}
    from datetime import timedelta
    from django.utils import timezone
    from apps.events.models import Event
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    event = local_row(Event, world)
    with boundary_tenant_write(world.space.pk):
        Event.objects.filter(pk=event.pk).update(status=Event.Status.PUBLISHED, ends_at=timezone.now() + timedelta(days=2))
    return {"pk": event.pk}


def extra_items():
    """Member-world slots whose model the shared resolver cannot name but the lane can: (operation, converter, selector, model, kind), the
    shape of `inv_slots_D07.eligible()`. The collaborative registration `pk` is an Event of the caller's own space."""
    from apps.events.models import Event
    from tests.census.inventory_census_D07 import operations
    return [(op, "int", "pk", Event, "model") for op in operations() if _name(op) == COLLABORATIVE and op.method == "POST"]


def change_type_facts(operation, world):
    """The type-change body names the second, free, on-sale ticket type that `transfers_on` (lane B shard 02) saved."""
    from tests.census.inv_lane_b_02_D07 import SECOND_TICKETS
    if _name(operation) == "member-ticket-change-type" and operation.method == "POST" and world.space.pk in SECOND_TICKETS:
        return {"ticket_type_id": SECOND_TICKETS[world.space.pk]}
    return {}


def approve_facts(operation, world):
    """The approval body names the design revision the signatory approves: the one `certificate_signatory` (shard 02) saved."""
    if _name(operation) == "events-programme-member-certificate-approve" and operation.method == "POST":
        revision = world.objects.get("events.EventCertificateTemplateRevision")
        if revision is not None:
            return {"template_revision_id": revision.pk}
    return {}


def away_certificate_design(operation, away, fixture):
    """The AWAY tenant's design revision for the preview probe's foreign `revision_id`: the generic fixture builder cannot make one (a
    revision needs a non-blank `parameters` document), so it is saved the way `certificate_signatory` saves the home one."""
    if _name(operation) != "events-programme-member-certificate-approval-preview":
        return
    from copy import deepcopy
    from django.apps import apps
    from apps.events.models import Event
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    from tests.events.programme.certificates.test_layers import document
    event = local_row(Event, away)
    revision = apps.get_model("events", "EventCertificateTemplateRevision")
    with boundary_tenant_write(away.space.pk):
        design = revision.objects.filter(event=event).first() or revision.objects.create(event=event, parameters=deepcopy(document()))
    away.objects["events.EventCertificateTemplateRevision"] = design


BUILDERS = [collaborative_event]
FACTS = [change_type_facts, approve_facts]
AWAY_PRESEED = [away_certificate_design]
PRESEED = [own_inbox_row, machine_use_registration, own_crew_signup]
