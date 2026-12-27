"""Round 21 (lane A, `r25`): makerspaces readers (profile, public page, kiosk, join funnel, embeds).

Same contract as rounds 15-20 (the REAL reader runs for a `world` tenant on / off / restored through `reader_cycle`). Where
the switch only picks a branch, the observation patches the callee of the branch the switch opens at the reader's own import
name and reports whether it ran. Django is imported lazily.
"""
from tests.census.r18_support_census_D13 import APPS, actor, event_row, fresh, gated, made_event, ns, space_case, value_case
from tests.census.r25_hr_census_D13 import _member, _person
from tests.census.r15_support_census_D13 import expected_answer

M = APPS + 'makerspaces/'


def _join_prefill(space, key):
    """Whether the join funnel asked the events module for the ticket's prefill."""
    from unittest import mock
    from apps.makerspaces.join_funnel import join_prefill
    with mock.patch('apps.events.join_funnel_adapter.registration_prefill', return_value={}) as prefill:
        try:
            join_prefill(_person(space, 'd13-r25-joiner'), fresh(space), registration_id=1)
        except Exception as exc:  # noqa: BLE001 - only whether the events seam was asked
            expected_answer(exc)
    return bool(prefill.called)


def _speaking(space, key):
    from datetime import timedelta
    from unittest import mock
    from django.utils import timezone
    from apps.makerspaces.profile_history_speaking import speaking_contributions
    event = ns(status='published', is_public=True, listing='listed', page_state='live', makerspace=fresh(space))
    row = ns(event=event, occurred_at=timezone.now() - timedelta(days=1))
    profile = ns(membership=ns(user=actor(), makerspace=fresh(space)))
    with mock.patch('apps.events.speaker_history.contributions_for', return_value=[row]):
        return len(speaking_contributions(profile))


def _crew(space, key):
    from unittest import mock
    from apps.makerspaces.public_page_crew import crew_section
    with mock.patch('apps.events.contributions.crew_reads.public_crew', return_value=[{'name': 'd13'}]):
        return crew_section('event', event_row(space), 'Crew') is not None


def _derived(space, key):
    """Both `events` reads of the public-page builder: the upcoming-events block and the stats block's event count."""
    from apps.makerspaces.public_page_derived import derived_payload
    owner = fresh(space)
    stats = {'show_published_event_count': True, 'show_public_inventory_units': False, 'publish_public_member_count': False}
    return (derived_payload('space', owner, 'upcoming_events', {}) is not None,
            'published_event_count' in str(derived_payload('space', owner, 'stats', stats)))


def _embed(module):
    def call(space, key):
        from unittest import mock
        from django.http import Http404
        from apps.makerspaces import website_views as views
        subject = ns(makerspace=fresh(space))
        adapter = ns(module=module, resolve=lambda slug, token: subject, page=lambda row: None, card=lambda row: {},
                     action_label='x')
        with mock.patch.object(views, 'adapter_for', return_value=adapter), \
                mock.patch.object(views, 'embed_response', return_value='embedded'):
            try:
                return views.WebsiteEmbedView().get(ns(), 'slug', module, 'token')
            except Http404:
                return 'hidden'
    return call


def _station_world(space):
    from apps.makerspaces.kiosk_station_services import create_station, start_session
    station, credential, pin = create_station(fresh(space), actor=actor(), name='d13-r25', kind='scanner')
    _, _, _, cookie, _ = start_session(credential.public_token, pin=pin)
    space._d13_r25_station = (str(credential.public_token), pin, cookie)


def _start(space, key):
    from apps.makerspaces.kiosk_station_services import start_session
    token, pin, _ = space._d13_r25_station
    return gated(lambda: start_session(token, pin=pin), key)


def _resolve(space, key):
    from apps.makerspaces.kiosk_station_services import resolve_session
    token, _, cookie = space._d13_r25_station
    return gated(lambda: resolve_session(token, cookie), key)


def seed_loan(space):
    from tests.return_helpers import make_issued_request, make_product
    from apps.hardware_requests.models import HardwareRequest
    from tests.accounts.account_factories import make_membership
    request = make_issued_request(space, actor(), [(make_product(space, 'D13 r25 loan'), 1)])
    HardwareRequest.objects.filter(pk=request.pk).update(return_due_at=None)
    make_membership(request.requester, space)
    space._d13_r25_borrower = request.requester


def _loans(space, key):
    from django.utils import timezone
    from apps.makerspaces.member_loans import member_loans
    rows = member_loans(fresh(space), space._d13_r25_borrower, timezone.now())
    return bool(rows) and rows[0]['renewal_refusal'] != 'renewals_off'


def seed_service_job(space):
    from apps.machines.models import MachineServiceRequest, ServiceBucket
    from tests.census.usage_world_census_D13 import machine
    member = _person(space, 'd13-r25-job')
    bucket = ServiceBucket.objects.get_or_create(machine=machine(space)[1], name='Service')[0]
    MachineServiceRequest.objects.create(makerspace=space, bucket=bucket, requester=member, member=member, title='d13 r25 job')
    space._d13_r25_job_member = member


def _service_activity(space, key):
    from unittest import mock
    from apps.makerspaces.member_activity_machine_service import machine_service_activity
    seen = []
    with mock.patch('apps.machines.service_workflow_cancel.owner_may_cancel',
                    side_effect=lambda row, user, *, service_enabled=None: seen.append(service_enabled) or False):
        machine_service_activity(fresh(space), space._d13_r25_job_member)
    return bool(seen) and seen[0] is True


def _daily(space, key):
    """How many times a source of module `key` was asked for milestones (a stand-in source per real one, same module)."""
    from datetime import date, timedelta
    from unittest import mock
    from zoneinfo import ZoneInfo
    from apps.makerspaces import profile_activity_public as public
    from apps.makerspaces.profile_activity_sources import FAMILY_CONSENTS, activity_sources
    asked = []
    sources = [ns(family=s.family, module=s.module, milestones=lambda scope, lo, hi: asked.append(1) or [])
               for s in activity_sources() if s.module == key]
    assert sources, key
    today = date.today()
    account = ns(show_activity_graph=True, **{name: True for name in FAMILY_CONSENTS.values()})
    with mock.patch.object(public, 'activity_window', return_value=(today - timedelta(days=1), today, ZoneInfo('UTC'))), \
            mock.patch.object(public, 'scopes_for', return_value=[ns(membership=ns(makerspace=fresh(space)))]), \
            mock.patch.object(public, 'activity_sources', return_value=sources):
        public.daily_activity(account, {})
    return len(asked) == len(sources)


def _daily_case(key):
    modules = {'events': ('events',), 'bookings': ('bookings',), 'machine_service': ('machine_service',),
               'request_workflow': ('request_workflow',)}[key]
    return value_case(M + 'profile_activity_public.py', 'daily_activity', (key,), _daily, modules=modules)


CASES = {
    'r25a_join_prefill': value_case(M + 'join_funnel.py', 'join_prefill', ('events',), _join_prefill,
                                    modules=('events', 'membership'), features=('membership.join_funnel',)),
    'r25a_speaking': value_case(M + 'profile_history_speaking.py', 'speaking_contributions', ('events',), _speaking,
                                lambda key, on: 1 if on else 0),
    'r25a_crew': value_case(M + 'public_page_crew.py', 'crew_section', ('feature:events.crew',), _crew,
                            features=('events.crew',), modules=('events',), seed=made_event),
    'r25a_derived': value_case(M + 'public_page_derived.py', 'derived_payload', ('events',), _derived,
                               lambda key, on: (on, on)),
    'r25a_embed_events': value_case(M + 'website_views.py', 'WebsiteEmbedView.get', ('feature:events.embed',), _embed('events'),
                                    lambda key, on: 'embedded' if on else 'hidden', features=('events.embed',), modules=('events',)),
    'r25a_embed_bookings': value_case(M + 'website_views.py', 'WebsiteEmbedView.get', ('feature:bookings.embed',),
                                      _embed('bookings'), lambda key, on: 'embedded' if on else 'hidden',
                                      features=('bookings.embed',), modules=('bookings',)),
    'r25a_kiosk_start': space_case(M + 'kiosk_station_services.py', 'start_session', ('feature:inventory.kiosk',), _start,
                                   features=('inventory.kiosk',), seed=_station_world),
    'r25a_kiosk_resolve': space_case(M + 'kiosk_station_services.py', 'resolve_session', ('feature:inventory.kiosk',), _resolve,
                                     features=('inventory.kiosk',), seed=_station_world),
    'r25a_member_loans': value_case(M + 'member_loans.py', 'member_loans', ('feature:loans.renewals',), _loans,
                                    features=('loans.renewals',), seed=seed_loan),
    'r25a_service_activity': value_case(M + 'member_activity_machine_service.py', 'machine_service_activity',
                                        ('machine_service',), _service_activity, modules=('machine_service', 'machines'),
                                        seed=seed_service_job),
    **{'r25a_daily_' + key: _daily_case(key) for key in ('events', 'bookings', 'machine_service', 'request_workflow')},
}
