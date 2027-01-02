"""Round 17 shared heavy worlds (decision 760 rules; D04 round 17): the programme fixtures the events suites already use, built in a NON-UTC space.

* ``help_world(case, patch)``  the mentoring world of ``tests/events/programme/mentoring/helpers.setup_help`` (event + posting + two approved mentors with
  profiles and grants, a led team, a ``pcb`` help type, the contributor ports double) in America/New_York; the ports global is restored by ``patch``.
* ``help_request(world, **values)`` / ``claimed_request(world, until)``  one persisted drop-in help row (``origin=attendee``, no team) with the boundary column set.
* ``retire(pks)``  cancels rows between probes (a state-only UPDATE that satisfies the claim-shape constraints) so one world serves every probe clock.
* ``probes(case)``  the three clocks ``end - 1us``, ``end``, ``end + 1us`` (``end`` = the scenario day's New York local midnight).
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.conf import settings as django_settings

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.scenarios_census_D04 import EDGE

DAY = timedelta(days=1)


def probes(case):
    end = case.bounds[1]
    return end, (end - EDGE, end, end + EDGE)


def help_world(case, patch):
    from apps.accounts.models import User
    from apps.events.contributions import ports as ports_module
    from apps.events.mentoring.models import EventHelpType
    from apps.events.models import Event
    from apps.makerspaces.models import Makerspace
    from tests.events.programme.mentoring.helpers import setup_help

    patch.setattr(django_settings, "PII_ENCRYPTION_ENABLED", False, raising=False)
    patch.setattr(ports_module, "_adapter", ports_module._adapter)  # setup_help installs the double; undo puts the old one back
    space, event, users, mentors, roles, team, adapter = setup_help(NS())
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    space.refresh_from_db()
    end = case.bounds[1]
    return NS(space=space, event=event, users=users, mentors=mentors, roles=roles, team=team, adapter=adapter, end=end,
              type=EventHelpType.objects.get(event=event, key="pcb"), ctx={Makerspace: space, User: users[0], Event: event})


def set_event_window(world, *, starts_at=None, ends_at=None):
    from apps.events.models import Event
    values = {key: value for key, value in (("starts_at", starts_at), ("ends_at", ends_at)) if value is not None}
    Event.objects.filter(pk=world.event.pk).update(**values)


def help_request(world, **values):
    from apps.events.mentoring.models import EventHelpRequest
    base = dict(event=world.event, makerspace=world.space, type=world.type, raised_by=world.users[0], origin="attendee",
                summary="Census help", exclusive_until=world.end - DAY, expires_at=world.end + 30 * DAY)
    base.update(values)
    return fill(EventHelpRequest, world.ctx, **base)


def claimed_request(world, until, mentor=0, **values):
    return help_request(world, state="claimed", claimed_by=world.roles[mentor], claim_uuid=uuid4(), claim_generation=1,
                        claim_expires_at=until, **values)


def retire(*pks):
    from apps.events.mentoring.models import EventHelpRequest
    EventHelpRequest.objects.filter(pk__in=pks).update(state="cancelled", claimed_by=None, claim_uuid=None,
                                                       claim_expires_at=None)


def admission_world(case, patch):
    """The hackathon admission world of ``tests/events/programme/admission/test_support.world`` (contract doubles for the cross-lane ports), New York space."""
    from contextlib import contextmanager, nullcontext
    from apps.events.hackathons import admission_ports, admission_transactions
    from apps.events.hackathons.admission_models import HackathonApplication, HackathonCocRevision, HackathonConfig
    from apps.events.hackathons.admission_ports import AdmissionIntegrations
    from apps.events.models import Event
    from tests.events.programme.admission.test_support import Bridge, Forms
    from tests.events.ticketing_helpers import account, event_space, open_event

    patch.setattr(django_settings, "PII_ENCRYPTION_ENABLED", False, raising=False)
    space = event_space("r17-" + uuid4().hex[:8])
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    event = open_event(space, capacity=1)
    owner = account("r17-" + uuid4().hex[:8])
    config = HackathonConfig.objects.create(event=event, enabled=True, review_mode="auto", offer_capacity=2,
        application_form={"schema_version": 2, "form_id": "application", "revision": 1, "questions": []})
    HackathonCocRevision.objects.create(event=event, revision=1, body="Be considerate.")
    bridge, notices = Bridge(), []

    def admit():
        """The real boundary issues the events admission grant; the contract double does it for this one event/tenant."""
        from apps.accounts.models import User
        from apps.encryption.events_admission import issue_grant
        issue_grant(event_ids={event.pk}, tenant_ids={space.pk}, account_ids=set(User.objects.values_list("pk", flat=True)),
                    subject=("census",), capabilities=("census",))

    @contextmanager
    def fences(*, tenant_ids, **kwargs):
        from apps.core.lock_order import enter_pii_fence
        enter_pii_fence(tenant_ids)  # the production port's order: privacy fences before any space row
        admit()
        yield

    def lock_event(*, event_id, **kwargs):
        admit()
        return Event.objects.select_for_update().get(pk=event_id)

    def scopes(*, event_id, account_ids):
        return ((space.pk,), tuple(sorted(set(account_ids) | set(
            HackathonApplication.objects.filter(event_id=event_id).values_list("member_id", flat=True)))))
    integrations = AdmissionIntegrations(registration=bridge, forms=Forms(), fences=fences,
        lock_event=lock_event,
        context_gate=lambda **kwargs: None, readiness=lambda **kwargs: "ready", public_profile=lambda **kwargs: None,
        reviewer_candidates=lambda **kwargs: (), subject_conflict=lambda **kwargs: False, has_submission=lambda **kwargs: False,
        reopen_submission_locked=lambda **kwargs: None, enqueue_notice=lambda **kwargs: notices.append(kwargs),
        assert_encryption_ready=lambda **kwargs: None, event_scopes=scopes, default_attendance_required=lambda **kwargs: True,
        upload_policy_supported=lambda **kwargs: True, storage_budget_used=lambda **kwargs: 0, storage_budget_limit=lambda **kwargs: None)
    patch.setattr(admission_ports, "_ports", integrations)
    patch.setattr(admission_transactions, "feature_enabled", lambda *args: True)
    patch.setattr(admission_transactions, "boundary_tenant_write", lambda *args: nullcontext())
    patch.setattr("apps.events.event_authority.require", lambda *args: None)
    patch.setattr("apps.events.event_authority.get_event", lambda actor, pk, permission, **_more: Event.objects.get(pk=pk))
    return NS(space=space, event=event, owner=owner, config=config, bridge=bridge, notices=notices, end=case.bounds[1],
              new_member=lambda: account("r17-" + uuid4().hex[:10]))


def offered(world, *, state="offered", member=None, **values):
    """One persisted application of the world's event; ``state`` / columns as given (RSVP window defaults to far)."""
    from apps.events.hackathons.admission_models import HackathonApplication
    from apps.events.models import EventRegistration
    member = member or world.new_member()
    registration = EventRegistration.objects.create(event=world.event, member=member, name=member.username,
        email=member.email, phone=member.phone, status="pending_approval", quoted_amount=0)
    base = dict(event=world.event, member=member, registration=registration, state=state, submitted_at=world.end - 10 * DAY,
                coc_revision=1, coc_accepted_at=world.end - 10 * DAY, offered_at=world.end - 5 * DAY, rsvp_due_at=world.end + 30 * DAY)
    base.update(values)
    return HackathonApplication.objects.create(**base)
