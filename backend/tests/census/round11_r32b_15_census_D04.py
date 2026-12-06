"""Round 32 lane B shard 15 (decisions 627, 760, 1016): organization self-creation daily limit (ELAPSED 24 hours of the account's own audit trail).

World: ``tests/organizations/test_self_creation.py`` (a verified member account, creation switched on, one per day). ``audit.record`` stamps ``datetime.now(UTC)`` from its own module, so that module and
``timezone.now`` are frozen together; the audit trail is append-only, so the first creation is built AT the scenario instant and the probes move the clock.

* ``organizations.services_self_service.create_self_service``  one creation per 24 elapsed hours: the earlier creation still counts at exactly ``+24 h`` (``created_at >= now - 1 day``), is refused at ``+24 h - 1us``
  and at ``+24 h``, and a new organization is accepted one microsecond after.
* ``makerspaces.public_page_derived.derived_payload``  the ``organization_events`` section splits the same organizer's event into upcoming / past on the one call instant: ``1/0`` up to ``ends_at``, ``0/1`` after.
* ``organizations.public_catalog.public_events_for``  an organizer's published public event is "upcoming" while ``ends_at >= now`` (inclusive) and "past" once ``ends_at < now`` (strict): ``liveness`` at
  ``end - 1us`` / ``end`` / ``end + 1us`` for both periods (an approved, public organization; a directory-listed space with Events on).
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.conf import settings as dj

from tests.census.round11_mk_world_census_D04 import fill, freeze_module
from tests.census.round11_r5_world_census_D04 import ZERO, freeze, liveness
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def self_service(case, patch):
    from django.utils import timezone

    from apps.accounts.models import User
    from apps.audit import services as audit_services
    from apps.organizations.models import Organization
    from apps.organizations.services_console import OrganizationConflict
    from apps.organizations.services_self_service import create_self_service
    patch.setattr(dj, "ORGANIZATION_SELF_CREATION_ENABLED", True, raising=False)
    patch.setattr(dj, "ORGANIZATION_SELF_CREATION_MAX_PER_DAY", 1, raising=False)
    patch.setattr(dj, "ORGANIZATION_SELF_CREATION_MAX_OWNED", 5, raising=False)
    tag = uuid4().hex[:8]
    actor = User.objects.create_user(username="r32b-org-" + tag, email=f"r32b-org-{tag}@example.test")
    User.objects.filter(pk=actor.pk).update(email_verified_at=timezone.now())
    actor.refresh_from_db()

    def at(instant):
        freeze(patch, instant)
        freeze_module(patch, audit_services, instant)

    at(case.now)
    create_self_service(actor, name="First " + tag, slug="r32b-first-" + tag)
    for instant in (case.now + DAY - EDGE, case.now + DAY):
        at(instant)
        with pytest.raises(OrganizationConflict):
            create_self_service(actor, name="Second " + tag, slug="r32b-second-" + tag)
    at(case.now + DAY + EDGE)
    assert create_self_service(actor, name="Second " + tag, slug="r32b-second-" + tag).pk, case.name
    assert Organization.objects.filter(created_by=actor).count() == 2, case.name


def organized_event(tenant, value):
    from apps.events.organizer_models import EventOrganizer
    from apps.organizations.models import Organization
    from tests.events.checkin_helpers import make_event
    tenant.space.public_site_enabled = True
    tenant.space.save(update_fields=["public_site_enabled"])
    tag = uuid4().hex[:8]
    organization = tenant.__dict__.get("organization") or Organization.objects.create(name="Org " + tag, slug="r32b-pub-" + tag, public_profile_enabled=True)
    tenant.organization = organization
    event = make_event(tenant.space, title="Open " + tag, starts_at=value - timedelta(hours=2), ends_at=value)
    fill(EventOrganizer, tenant.ctx, event=event, organization=organization)
    return event


def events_call(period):
    def call(invoke, tenant, at, row):
        from apps.organizations.public_catalog import public_events_for
        return [event.pk for event in invoke(tenant.organization, period=period, now=at)]
    return call


def public_events(case, patch):
    from apps.organizations.public_catalog import public_events_for  # noqa: F401  (the adapters below bind it through callable_case)
    key_name = key("organizations.public_catalog", "public_events_for")
    liveness(key_name, ((organized_event, "live_gte", ZERO),), events_call("upcoming"), scoped=False)(case, patch)
    liveness(key_name, ((organized_event, "due_lt", ZERO),), events_call("past"), scoped=False)(case, patch)


def derived(case, patch):
    from tests.census.round11_mk_world_census_D04 import mk_world
    from tests.census.round11_r5_world_census_D04 import tenants
    from apps.makerspaces.public_page_derived import derived_payload
    own, _ = tenants(mk_world(case))
    end = case.bounds[1]
    organized_event(own, end)
    for at, upcoming, past in ((end - EDGE, 1, 0), (end, 1, 0), (end + EDGE, 0, 1)):
        freeze(patch, at)
        out = derived_payload("organization", own.organization, "organization_events", {"title": "Events"})
        assert (out["upcoming"]["count"], out["past"]["count"]) == (upcoming, past), (case.name, at, out["upcoming"]["count"], out["past"]["count"])


CASES = {key("makerspaces.public_page_derived", "derived_payload"): derived,
         key("organizations.services_self_service", "create_self_service"): self_service,
         key("organizations.public_catalog", "public_events_for"): public_events}
DATABASE_CASES = set(CASES)
