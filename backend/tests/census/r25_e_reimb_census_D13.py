"""Round 25 (lane e, `r25e`): the event-reimbursement readers round 23 could not reach (they need the pytest `world` fixture).

The world is ported to plain helpers in `r25_e_world_census_D13.py`. Every case runs the REAL reader for a `world` census tenant
on / off / restored and observes the behaviour the switch changes: the typed refusal of a gate, or - for an eligibility
reader whose on-phase body ends in a database read or a boolean - the first statement that only runs once the switch passed
(a callee that is called, a context key that is read). Django is imported lazily.
"""
from types import SimpleNamespace

from tests.census.r25_c_support_census_D13 import APPS, D, fresh, gated, space_case
from tests.census.r25_e_world_census_D13 import (
    overridden, seed_offered_award, seed_staff_registration, seed_world, world_of,
)

BASE = APPS + 'event_reimbursements/'
MODULES = ('events', 'event_reimbursements')
ACCOUNT = ('events.account_registration',)
EVENTS = ('events',)


def _event(world):
    from apps.events.models import Event
    return Event.objects.select_related('makerspace').get(pk=world.event.pk)


def _check_read(space, key):
    from apps.event_reimbursements.http import check_read
    world = world_of(space)
    with overridden(space):
        return gated(lambda: check_read(world.finance, _event(world)), key)


def _command(space, key):
    from apps.event_reimbursements.transactions import command
    from tests.event_reimbursements.conftest import cmd, keyless_setup
    world = world_of(space)

    def run():
        with overridden(space), keyless_setup():
            with command(event_id=world.event.pk, actor=world.manager, data=cmd(), action='programme.d13r25e',
                         finance=True, request=world.finance):
                pass
    return gated(run, key)


def _file_claim(space, key):
    from apps.event_reimbursements.staff_claims import file_claim
    from tests.event_reimbursements.conftest import cmd, keyless_setup
    world = world_of(space)

    def run():
        with overridden(space), keyless_setup():
            file_claim(request=world.finance, event_id=world.event.pk,
                       data=cmd(currency='INR', amount_minor=1000, category='rail', note='r25e'))
    return gated(run, key)


def _crew_pool(space, key):
    from apps.event_reimbursements.pools import create_crew_pool
    from tests.event_reimbursements.conftest import cmd, keyless_setup
    world = world_of(space)

    def run():
        with overridden(space), keyless_setup():
            create_crew_pool(request=world.finance, event_id=world.event.pk, data=cmd(initial_total_minor=1000))
    return gated(run, key)


def _resolve(space, key):
    from unittest import mock
    from django.utils import timezone
    from apps.event_reimbursements.award_models import GrantAward
    from apps.event_reimbursements.reminders import award_identity, resolve
    from apps.operations.models_reminders import ReminderSchedule
    schedule = ReminderSchedule.objects.get(pk=space._d13_r25e_schedule.pk)
    with overridden(space), mock.patch('apps.notifications.inbox.eligible_owner', return_value=True):
        # Events off and on again pauses and resumes the programme, which re-issues the offer's deadline revision.
        # Discovery would schedule the current one, so the reminder asks about that (in memory only).
        award = GrantAward.objects.get(pk=int(schedule.subject.split(':')[1]))
        schedule.subject, schedule.due_at = award_identity(award), award.accept_by
        row = resolve(fresh(space), schedule, timezone.now(), award=True)
    return 'reached' if row is not None else 'refused'


class _Context(dict):
    """The envelope context of the notice reader: records which keys the reader looked up."""
    looked = None

    def get(self, name, default=None):
        self.looked.append(name)
        return super().get(name, default)


def _notice_eligible(space, key):
    from unittest import mock
    from apps.event_reimbursements import notices
    from apps.event_reimbursements.models import GrantAward
    award = GrantAward.objects.select_related('request__event__makerspace').get(pk=space._d13_r25e_award.pk)
    context = _Context(subject_kind='award', kind='award_reminder')
    context.looked = []
    envelope = SimpleNamespace(makerspace_id=space.pk, source_id=award.pk, recipient_id=award.request.member_id,
                               revision=str(award.version), context=context)
    with overridden(space), mock.patch.object(notices, 'eligible_owner', return_value=True):
        notices.eligible(envelope)
    return 'reached' if 'kind' in context.looked else 'refused'


def _queue_eligible(space, key):
    from unittest import mock
    from apps.event_reimbursements import queue_notices
    world = world_of(space)
    seen = []
    envelope = SimpleNamespace(makerspace_id=space.pk, source_id=world.programme.pk, recipient=world.manager,
                               recipient_id=world.manager.pk, event='reimbursement.queue',
                               revision=str(world.programme.version), context={})
    with overridden(space), mock.patch.object(queue_notices, 'authorized',
                                              side_effect=lambda *args: seen.append(args) or False):
        queue_notices.eligible(envelope)
    return 'reached' if seen else 'refused'


def _reach(key, on):
    return 'reached' if on else 'refused'


CASES = {
    'r25e_reimb_check_read': space_case(BASE + 'http.py', 'check_read', EVENTS, _check_read, modules=MODULES,
                                        features=ACCOUNT, seed=seed_world),
    'r25e_reimb_command': space_case(BASE + 'transactions.py', 'command', EVENTS, _command, modules=MODULES,
                                     features=ACCOUNT, seed=seed_world),
    'r25e_reimb_file_claim': space_case(BASE + 'staff_claims.py', '_require_staff_claims',
                                        ('feature:events.staff_claims',), _file_claim, modules=MODULES,
                                        features=ACCOUNT, seed=seed_staff_registration),
    'r25e_reimb_file_claim_events': space_case(BASE + 'staff_claims.py', 'file_claim', EVENTS, _file_claim,
                                               modules=MODULES, features=(*ACCOUNT, 'events.staff_claims'),
                                               seed=seed_staff_registration),
    'r25e_reimb_crew_pool': space_case(BASE + 'pools.py', 'create_crew_pool', ('feature:events.crew_claims',),
                                       _crew_pool, modules=MODULES, features=ACCOUNT, seed=seed_world),
    'r25e_reimb_resolve': D((BASE + 'reminders.py', 'resolve'), EVENTS, _resolve, _reach, modules=MODULES,
                            features=ACCOUNT, seed=seed_offered_award),
    'r25e_reimb_notice_eligible': D((BASE + 'notices.py', 'eligible'), EVENTS, _notice_eligible, _reach, modules=MODULES,
                                    features=ACCOUNT, seed=seed_offered_award),
    'r25e_reimb_queue_eligible': D((BASE + 'queue_notices.py', 'eligible'), EVENTS, _queue_eligible, _reach,
                                   modules=MODULES, features=ACCOUNT, seed=seed_world),
}

SHADOW_PAIRS = (
    ('r25e_reimb_command', 'events'),
)
