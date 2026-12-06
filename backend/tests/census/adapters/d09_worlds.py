"""Select existing domain fixtures by the product's programme owner catalogue."""
from datetime import timedelta

from django.db import transaction

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter


def programme_operation(operation):
    from apps.accounts.programme_route_catalog import BY_NAME
    from tests.census.adapters.d07_workflow_rows import FAMILIES

    owner = BY_NAME.get(operation.name.rsplit(":", 1)[-1], ((), None))[1]
    return owner in {"event", "series"} or operation.view_key.startswith(FAMILIES)


def new_programme_world(operation):
    # 1290 sweep: scope preparation and workflow rows to one mount and transport;
    # backend/apps/events/services_write_boundary.py:129, backend/apps/events/credentials/preparation.py:14,
    # backend/apps/events/hackathons/views_review.py:77, backend/apps/events/judging/views_definitions.py:139
    from django.db import connection
    from django.utils import timezone
    from apps.makerspaces.models import MakerspaceMembership
    from tests.census.adapters.d02_construction_keys import construction_keys
    from tests.census.adapters.d02_programme_world import seed_programme
    from tests.census.adapters.d07_workflow_rows import ACTIVE_FAMILIES
    from tests.census.adapters.d09_factory import seeded_world
    from tests.events.checkin_helpers import make_event, register

    assert connection.get_autocommit() and not connection.in_atomic_block
    world = seeded_world()
    actor = world.actor
    actor.email = f"{world.space.slug}@example.test"
    actor.phone, actor.display_name, actor.email_verified_at = "+919876543210", "D09 Maker", timezone.now()
    actor.save(update_fields=["email", "phone", "display_name", "email_verified_at"])
    role = world.space.roles.get(slug="member")
    MakerspaceMembership.objects.get_or_create(makerspace=world.space, user=actor, defaults={
        "role": role.legacy_role or "custom", "assigned_role": role, "status": "active",
    })
    dates = {}
    if operation.view_key.startswith(ACTIVE_FAMILIES):
        # 1290 sweep: establish the running mentoring window before participation;
        # backend/apps/events/mentoring/configuration_workflow.py:39, backend/apps/events/mentoring/office_hours_workflow.py:65
        now = timezone.now()
        dates = {"starts_at": now - timedelta(hours=1), "ends_at": now + timedelta(hours=3)}
    from tests.census.adapters.d09_event_mounts import TICKET_CLAIM

    # 1290 sweep: the claim token belongs to a verified attendee without a registration;
    # backend/apps/events/orders_claims.py:27-43,70-76
    if operation.name.rsplit(":", 1)[-1] == TICKET_CLAIM:
        from tests.events.ticketing_helpers import open_event

        world.objects.update(event=open_event(world.space), member=actor)
        return world
    event = make_event(world.space, **dates)
    world.objects.update(event=event, member=actor)
    participant = ".views_application." not in operation.view_key
    with construction_keys(world.space):
        registration = register(event, actor) if participant else None
        if registration is not None:
            world.objects["registration"] = registration
        seed_programme(world.objects, event, actor, registration, participant=participant, workflow=True)
    return world


class DomainWorlds:
    def __init__(self, ordinary):
        self.ordinary = ordinary
        self.programme = None
        self.failure = None

    def for_operation(self, operation):
        from apps.accounts.programme_route_catalog import BY_NAME

        owner = BY_NAME.get(operation.name.rsplit(":", 1)[-1], ((), None))[1]
        if owner not in {"event", "series"}:
            return self.ordinary
        if self.failure is not None:
            raise UnsupportedAdapter(self.failure)
        if self.programme is None:
            from tests.census.adapters.d02_dispatch import seeded_world
            try:
                # Credential preparation must precede every domain atomic
                # block. Callers use committed transactional test isolation.
                programme = seeded_world()
                from apps.makerspaces.public_profile_handles import claim_for_signup, has_handle
                if not has_handle(programme.actor):
                    # Same caller-owned creation transaction as ordinary setup;
                    # the programme's key preparation above stays outside it.
                    with transaction.atomic():
                        assert claim_for_signup(programme.actor) is not None
                self.programme = programme
            except Exception as error:
                self.failure = f"D02 programme world: {type(error).__name__}: {error}"
                raise UnsupportedAdapter(self.failure) from error
        return self.programme
