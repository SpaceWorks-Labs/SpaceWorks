"""Round 23 staged-forms world (decision 760 rules): the ``tests/events/staged_forms/conftest.py`` aggregates (``definition`` / ``participant``) in a New York space.

* ``stage_world(case, patch)``  space (America/New_York), owner + staff manager, a published ordinary event ``[end, end + 1 day)``, one registered participant,
  ``w.subject`` (the ``Participant``). ``outer(w)`` is the events write boundary the staged-forms suite uses (yields ``(event, locks)``).
* ``assign(w, opens, due, state, **definition)``  a real assignment through ``activate_locked`` (under the real clock) whose clock columns are then moved to the probe
  boundary by a queryset UPDATE (the fixture builds the row, the function under proof is what runs at the frozen instants).
* ``probes(case)`` = the three clocks ``end - 1us``, ``end``, ``end + 1us``.
"""
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.conf import settings as django_settings

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)


def probes(case):
    end = case.bounds[1]
    return end, (end - EDGE, end, end + EDGE)


def stage_world(case, patch):
    from cryptography.fernet import Fernet
    from django.utils import timezone
    from apps.accounts.models import User
    from apps.events.models import Event
    from apps.events.staged_forms.trigger_service import Participant
    from apps.makerspaces.models import Makerspace
    from tests.accounts.account_factories import grant_staff_role
    from tests.events.staged_forms.conftest import participant

    for name, value in (("PII_ENCRYPTION_ENABLED", False), ("ACCOUNT_SAVED_DETAILS_ENABLED", True), ("ACCOUNT_PII_KEY_BROKER", "local"),
                        ("ACCOUNT_PII_MASTER_KEY", Fernet.generate_key().decode()), ("ACCOUNT_PII_MASTER_KEY_PREVIOUS", "")):
        patch.setattr(django_settings, name, value, raising=False)
    end = case.bounds[1]
    space = Makerspace.objects.create(name="Stages", slug="stages-" + uuid4().hex[:10], timezone="America/New_York")
    space.enabled_modules = [key for key in space.enabled_modules if key not in ("notifications", "event_reimbursements")]
    space.enabled_features = list(set(space.enabled_features) | {"events.account_registration"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    owner = User.objects.create_user(username="owner-" + uuid4().hex[:10], account_kind="member")
    manager = User.objects.create_user(username="staff-" + uuid4().hex[:10], account_kind="member")
    grant_staff_role(manager, space)
    event = Event.objects.create(makerspace=space, title="ordinary", status="published", is_public=True, starts_at=end,
                                 ends_at=end + DAY, timezone_name="America/New_York", registration_audience="accounts")
    env = NS(space=space, event=event, owner=owner, manager=manager, kind="ordinary", now=timezone.now())
    registration, application = participant(env)
    return NS(env=env, space=space, event=event, owner=owner, manager=manager, end=end, registration=registration,
              application=application, subject=Participant(event, owner.pk, registration, application))


@contextmanager
def outer(w):
    from apps.events import event_authority
    from apps.events.models import Event
    from apps.events.programme_locks import current_locks
    from apps.events.services_write_boundary import write_boundary
    from apps.events.staged_forms.trigger_service import Participant
    with write_boundary(w.event, lock_only_tenants=(),
        pii_tenants=(w.event.makerspace_id,), write_tenants=(w.event.makerspace_id,),
        actor=w.manager, account_ids=(w.owner.pk,), command="staged_forms.transactions.command",
        revalidate=lambda fresh: event_authority.require(w.manager, fresh, "edit_details")):
        event = Event.objects.select_for_update().get(pk=w.event.pk)
        w.subject = Participant(event, w.owner.pk, w.registration, w.application)
        yield event, current_locks(event.pk)


def assign(w, locks, opens, due, state="open", **values):
    from apps.events.staged_forms.response_models import StageFormAssignment
    from apps.events.staged_forms.stage_workflow import activate_locked
    from tests.events.staged_forms.conftest import definition
    row = definition(w.env, key="s" + uuid4().hex[:10], **values)
    assignment = activate_locked(definition=row, subject=w.subject, locks=locks)
    StageFormAssignment.objects.filter(pk=assignment.pk).update(opens_at=opens, base_due_at=due, effective_due_at=due, state=state)
    assignment.refresh_from_db()
    return assignment


__all__ = ["DAY", "EDGE", "HOUR", "assign", "freeze", "outer", "probes", "stage_world"]
