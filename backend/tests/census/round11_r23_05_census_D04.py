"""Round 23 shard 05 (decisions 627, 760): event credentials on the ``tests/events/programme/credentials`` world (real key material, ``event_command`` boundary), New York space.

* ``credentials.workflow.issue_locked``  issuing needs ``window.closes_at > now`` (``ends_at + EVENT_CHECKIN_WINDOW_AFTER_HOURS`` elapsed hours), refusing ``credential_expired`` at the instant;
                                         the row's ``expires_at`` is exactly that closing instant
* ``credentials.workflow.expire``        a credential is revoked as ``expired`` when ``expires_at <= now`` (inclusive), never before
* ``credentials.resolution.resolve``     a scanned credential resolves only while ``expires_at > now`` (a credential expiring AT the clock is dead)
"""
import base64
from datetime import timedelta
from uuid import uuid4

from django.conf import settings as django_settings

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)
_C = "events.credentials."


def _world(case, patch):
    from apps.makerspaces.models import Makerspace
    from tests.events.checkin_helpers import make_event, make_member, make_space, make_staff
    patch.setattr(django_settings, "EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION", 1, raising=False)
    patch.setattr(django_settings, "EVENT_REGISTRATION_CREDENTIAL_KEYS", {"1": base64.b64encode(b"e" * 32).decode()}, raising=False)
    patch.setattr(django_settings, "EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY", base64.b64encode(b"d" * 32).decode(), raising=False)
    end = case.bounds[1]
    space = make_space("cred-" + uuid4().hex[:8])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    after = timedelta(hours=django_settings.EVENT_CHECKIN_WINDOW_AFTER_HOURS)
    event = make_event(space, starts_at=end - 3 * DAY, ends_at=end - after)  # window closes AT ``end``
    return end, space, event, make_staff(space), lambda: make_member(space, "m" + uuid4().hex[:8])


def _issue(event, operator, registration, member):
    from apps.events.credentials.boundary import event_command
    from apps.events.credentials.preparation import prepared_issue
    from apps.events.credentials.workflow import issue_locked
    with event_command(event.pk, actor=operator, permission="check_in", account_ids=(member.pk,)) as (locked, actor):
        registration.event = locked
        return issue_locked(locked, registration, actor=actor, prepared=prepared_issue(locked.pk, registration.pk))


def issue_locked(invoke, case, patch):
    from apps.events.credentials.boundary import event_command
    from apps.events.credentials.errors import ProgrammeConflict
    from apps.events.credentials.preparation import prepared_issue
    from tests.events.checkin_helpers import register
    end, space, event, operator, new_member = _world(case, patch)
    for at, closed in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
        member = new_member()
        registration = register(event, member)
        freeze(patch, at)
        try:
            with event_command(event.pk, actor=operator, permission="check_in", account_ids=(member.pk,)) as (locked, actor):
                registration.event = locked
                row = invoke(locked, registration, actor=actor, prepared=prepared_issue(locked.pk, registration.pk))
            refused = False
        except ProgrammeConflict as error:
            assert error.detail.code == "credential_expired", (case.name, at, error.detail)
            refused = True
        assert refused is closed, (case.name, at)
        if not refused:
            assert row.expires_at == end, (case.name, at, row.expires_at)


def _issued(case, patch):
    from tests.events.checkin_helpers import register
    end, space, event, operator, new_member = _world(case, patch)
    member = new_member()
    registration = register(event, member)
    freeze(patch, end - DAY)  # inside the window, so the real issue path runs
    credential = _issue(event, operator, registration, member)
    return end, event, operator, member, registration, credential


def expire(invoke, case, patch):
    from apps.events.credentials.models import EventRegistrationCredential
    end = case.bounds[1]
    for at, expired in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
        _, event, _, _, registration, credential = _issued(case, patch)
        freeze(patch, at)
        invoke(event.pk)
        credential = EventRegistrationCredential.objects.get(pk=credential.pk)
        assert (credential.revoked_at is not None) is expired, (case.name, at, credential.revoked_at)
        if expired:
            assert credential.revoked_at == at, (case.name, at)


def resolve(invoke, case, patch):
    from django.http import Http404
    from rest_framework.exceptions import NotFound
    from apps.events.member_ticket_read import owner_ticket_read
    from apps.events.credentials.workflow import owner_payload
    from tests.events.admitted_setup_r41_cx11a import admitted
    end = case.bounds[1]
    for at, dead in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
        _, event, operator, member, registration, credential = _issued(case, patch)
        token = owner_ticket_read(registration, actor=member, project=lambda: owner_payload(registration, actor=member))
        freeze(patch, at)
        try:
            with admitted(event, operator, command="credentials.workflow.command", permission="check_in"):
                got = invoke(event, token, actor=operator)
            refused = False
        except (NotFound, Http404):
            refused = True
        assert refused is dead, (case.name, at)
        if not refused:
            assert got["registration_id"] == registration.pk, (case.name, at)


def _case(module, name, exercise):
    operation = key(_C + module, name)
    return operation, callable_case(operation, exercise)


CASES = dict((
    _case("workflow", "issue_locked", issue_locked),
    _case("workflow", "expire", expire),
    _case("resolution", "resolve", resolve),
))
DATABASE_CASES = set(CASES)
