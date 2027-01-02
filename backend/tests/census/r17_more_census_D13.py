"""Round 17 (part c): broadcast authorizers, claim switches, staff search sources and a few stand-in readers."""
from tests.census.r17_support_census_D13 import (
    APPS, actor, empty_list, fresh, gated, made_event, made_room, ns, quiet, sentinel, space_case, value_case,
)
from tests.census.r15_support_census_D13 import expected_answer
from tests.census.r15_support_census_D13 import machine_row, seed_machine
from tests.census.r18_support_census_D13 import queried

TERM = 'd13zz'


def coded(function, code):
    """'refused' only for the typed `PayoutError` with this code (the switch's own refusal); anything else went on."""
    try:
        function()
    except Exception as exc:  # noqa: BLE001 - the on-phase body runs against a stand-in programme and fails past the gate
        expected_answer(exc)
        detail = getattr(exc, 'detail', None)
        return 'refused' if isinstance(detail, dict) and detail.get('code') == code else 'reached'
    return 'reached'


def _functional_links(space, key):
    from apps.makerspaces.public_page_projection import functional_links
    return any(link['family'] == 'inventory' for link in functional_links(fresh(space))['links'])


def _warranty_status(space, key):
    from apps.warranty.models import Warranty
    from apps.machines.serializers_machines import MachineSerializer
    machine = machine_row(space)
    return queried(lambda: MachineSerializer().get_warranty_status(machine), Warranty._meta.db_table)


def _claims(flag):
    def call(space, key):
        from apps.event_reimbursements.config_models import ReimbursementProgramme
        from apps.event_reimbursements.eligibility import validate_request
        from apps.events.models import Event
        programme = ReimbursementProgramme(event=Event(makerspace=fresh(space)))
        return coded(lambda: validate_request(programme, {'estimates': []}, {flag: True}), flag + '_claims_disabled')
    return call


def _event_return_due(space, key):
    from django.utils import timezone
    from apps.events.models_loan_context import EventLoanContext
    from apps.hardware_requests.models import HardwareRequest
    from apps.separability.equipment_context_bridge import event_return_due
    loan = HardwareRequest(pk=0, makerspace=fresh(space))
    return queried(lambda: event_return_due(loan, timezone.now()), EventLoanContext._meta.db_table)


def _loan_event(space, key):
    from apps.hardware_requests.loan_event_notice import loan_event
    from apps.hardware_requests.models import HardwareRequest
    return sentinel(lambda: loan_event(HardwareRequest(makerspace=fresh(space))), None)


def _venue_exempt(space, key):
    from apps.accounts.models import User
    from apps.bookings.included_hours import event_venue_exempt
    from apps.bookings.models import BookableSpace, Booking
    from apps.events.models import EventBookingDecision
    room = BookableSpace(makerspace=fresh(space))
    return queried(lambda: event_venue_exempt(room, User(pk=0), actor(), Booking(pk=0)),
                   EventBookingDecision._meta.db_table)


def _record_issue(space, key):
    from apps.hardware_requests.kit_checklists import record_issue
    from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
    loan = HardwareRequest(pk=0, makerspace=fresh(space))
    return queried(lambda: record_issue(actor(), loan, None, []), HardwareRequestItem._meta.db_table)


def _room(space):
    from apps.bookings.models import BookableSpace
    return BookableSpace.objects.select_related('makerspace').get(pk=space._d13_room.pk)


def _booking_authorize(space, key):
    from apps.bookings.broadcasts import authorize
    campaign = ns(space=_room(space), makerspace_id=space.pk, makerspace=None)
    return gated(lambda: authorize(campaign, actor()), key)


def _event_authorize(space, key):
    from apps.events.broadcasts import authorize
    from apps.events.models import Event
    event = Event.objects.select_related('makerspace').get(pk=space._d13_event.pk)
    campaign = ns(event=event, makerspace_id=space.pk, status='draft', available_at=None)
    return gated(lambda: authorize(campaign, actor()), key)


def _may_move_room(space, key):
    from apps.events.venue_offers import _may_move_room
    return bool(_may_move_room(actor(), ns(space=_room(space))))


def _photo_batch(space, key):
    from apps.card_designs.photo_batch_holders import authorise
    return gated(lambda: authorise(actor(), 'member_card', space.pk), key)


def _publish_for(space, key):
    from django.db import transaction
    from apps.card_designs.models import CardNumberScheme
    from apps.card_designs.models_designs import CardDesign
    from apps.card_designs.numbering_publish import publish_for
    design = CardDesign(domain='member_cards', makerspace=fresh(space))

    def run():
        with transaction.atomic():
            publish_for(actor(), design)
    return queried(run, CardNumberScheme._meta.db_table)


def _borrower_caps(space, key):
    from apps.inventory.availability_loan_limits import _borrower_caps
    from apps.makerspaces.models import MembershipTerm
    return queried(lambda: _borrower_caps(fresh(space), actor()), MembershipTerm._meta.db_table)


def _borrow_limits(space, key):
    from apps.hardware_requests.models import HardwareRequest
    from apps.inventory.availability_loan_limits import enforce_borrow_limits
    return queried(lambda: enforce_borrow_limits(fresh(space), actor(), 1), HardwareRequest._meta.db_table)


def seed_search(space):
    from apps.bookings.models import BookableSpace
    from apps.machines.models import Machine, MachineType
    from tests.accounts.deletion_factories import booking
    from tests.census.usage_world_census_D13 import person
    from tests.events.checkin_helpers import make_event
    made = booking(person('d13-r17-searcher'), space)
    BookableSpace.objects.filter(pk=made.space_id).update(name=TERM + ' room')
    make_event(space, title=TERM + ' event')
    kind = MachineType.objects.create(makerspace=space, name=TERM + ' type', slug=TERM + '-type')
    Machine.objects.create(makerspace=space, machine_type=kind, name=TERM + ' machine')


def seed_job(space):
    from django.utils import timezone
    from apps.machines.models import Machine, MachineServiceRequest, MachineType, ServiceBucket
    from tests.census.usage_world_census_D13 import person
    kind = MachineType.objects.create(makerspace=space, name=TERM + ' type', slug=TERM + '-type')
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name=TERM + ' machine')
    space._d13_job = MachineServiceRequest.objects.create(
        makerspace=space, bucket=ServiceBucket.objects.create(machine=machine, name='Main'), assigned_machine=machine,
        requester=person('d13-r17-requester'), title='Job', status='completed', completed_at=timezone.now(),
        actual_minutes=180)


def _search_entity(entity):
    def call(space, key):
        from apps.admin_api.search import search_hits
        return entity in {hit['entity'] for hit in search_hits(actor(), fresh(space), TERM, 5)}
    return call


def _job_hits(space, key):
    from apps.admin_api.search_sources_more import extra_hits
    return 'jobs' in {hit['entity'] for hit in extra_hits(actor(), fresh(space), str(space._d13_job.pk), 5)}


SEARCH = dict(modules=('bookings', 'events', 'machines'), seed=seed_search)
CASES = {
    'r17_functional_links': value_case(APPS + 'makerspaces/public_page_projection.py', 'functional_links',
                                       ('feature:loans.enabled',), _functional_links, modules=('public_inventory',)),
    'r17_warranty_status': space_case(APPS + 'machines/serializers_machines.py', 'MachineSerializer.get_warranty_status',
                                      ('feature:machines.warranty',), _warranty_status, modules=('machines',),
        seed=seed_machine),
    'r17_staff_claims': space_case(APPS + 'event_reimbursements/eligibility.py', 'validate_request',
                                   ('feature:events.staff_claims',), _claims('staff'),
                                   modules=('events', 'event_reimbursements')),
    'r17_crew_claims': space_case(APPS + 'event_reimbursements/eligibility.py', 'validate_request',
                                  ('feature:events.crew_claims',), _claims('crew'),
                                  modules=('events', 'event_reimbursements')),
    'r17_event_return_due': space_case(APPS + 'separability/equipment_context_bridge.py', '_event_links',
                                       ('events',), _event_return_due),
    'r17_bookings_authorize': space_case(APPS + 'bookings/broadcasts.py', 'authorize', ('notifications', 'email'),
                                         _booking_authorize, modules=('bookings', 'notifications', 'email'),
                                         features=('bookings.broadcasts',), seed=made_room),
    'r17_events_authorize': space_case(APPS + 'events/broadcasts.py', 'authorize', ('notifications', 'email'),
                                       _event_authorize, modules=('events', 'notifications', 'email'),
                                       features=('events.broadcasts',), seed=made_event),
    'r17_may_move_room': value_case(APPS + 'events/venue_offers.py', '_may_move_room',
                                    ('feature:bookings.staff_tools',), _may_move_room, modules=('bookings',),
                                    seed=made_room),
    'r17_loan_event': space_case(APPS + 'hardware_requests/loan_event_notice.py', 'loan_event', ('events',),
                                 _loan_event),
    'r17_venue_exempt': space_case(APPS + 'bookings/included_hours.py', 'event_venue_exempt', ('events',),
                                   _venue_exempt),
    'r17_record_issue': space_case(APPS + 'hardware_requests/kit_checklists.py', 'record_issue',
                                   ('feature:loans.kit_checklist',), _record_issue),
    'r17_photo_batch': space_case(APPS + 'card_designs/photo_batch_holders.py', 'authorise', ('membership',),
                                  _photo_batch),
    'r17_publish_for': space_case(APPS + 'card_designs/numbering_publish.py', 'publish_for',
                                  ('feature:membership.card_numbering',), _publish_for, modules=('membership',)),
    'r17_borrower_caps': space_case(APPS + 'inventory/availability_loan_limits.py', '_borrower_caps', ('membership',),
                                    _borrower_caps),
    'r17_borrow_limits': space_case(APPS + 'inventory/availability_loan_limits.py', 'enforce_borrow_limits',
                                    ('feature:loans.limits',), _borrow_limits),
    'r17_search_bookings': value_case(APPS + 'admin_api/search.py', 'search_hits', ('bookings',),
                                      _search_entity('bookings'), **SEARCH),
    'r17_search_events': value_case(APPS + 'admin_api/search.py', 'search_hits', ('events',),
                                    _search_entity('events'), **SEARCH),
    'r17_search_machines': value_case(APPS + 'admin_api/search.py', 'search_hits', ('machines',),
                                      _search_entity('machines'), **SEARCH),
    'r17_search_jobs': value_case(APPS + 'admin_api/search_sources_more.py', 'extra_hits',
                                  ('machines', 'machine_service'), _job_hits, modules=('machines', 'machine_service'),
                                  seed=seed_job),
}
