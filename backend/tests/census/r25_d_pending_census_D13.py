"""Round 24, lane D (`r25d`): the contextual-equipment readers and the direct-loan return view.

Same contract as rounds 15-21: the REAL reader runs for a `world` tenant on / off / restored (`reader_cycle`), or through
`shadow_cycle` for the one pair listed in `r25_cases_d_census_D13.SHADOW_PAIRS`. `_create_pending` is driven with the SELF
intent, where the borrower is the actor: every line before the toggled switch is real, and each case observes only what that
switch decides (a typed refusal, the branch that ran, or the value handed on). Django is imported lazily.

Two readers hand the switch to a helper as an OPERAND: `public_safe(..., consumables_enabled=feature_enabled(...))`. With the
real helper, a consumable-only kit is hidden whenever consumables are off, so the later `require_feature(consumables)` line
can never run in the off phase. The case therefore holds the helper's verdict fixed (a recorder at the reader's own import
name that also reports the operand it was given) and lets the second line read the real switch: the operand proves the first
line (True on, False off), the typed refusal proves the second.
"""
from tests.census.r14_support_census_D13 import reach
from tests.census.r18_support_census_D13 import APPS, fresh, gated, http_gated, space_case, value_case
from tests.census.r15_support_census_D13 import CaseStop, expected_answer

HR = APPS + 'hardware_requests/'
EXECUTION = HR + 'contextual_equipment_execution.py'
SERVICE = HR + 'contextual_equipment_service.py'


def seed_user(space):
    from tests.accounts.account_factories import make_membership
    from tests.census.usage_world_census_D13 import person
    user = person('d13-r25d-borrower-' + str(space.pk))
    make_membership(user, space)
    space._d13_r25d_user = user


def seed_registration(space):
    from tests.events.checkin_helpers import make_event, register
    seed_user(space)
    space._d13_r25d_registration = register(make_event(space), space._d13_r25d_user)


def seed_booking(space):
    from datetime import timedelta
    from django.utils import timezone
    from apps.bookings.models import BookableSpace, Booking
    seed_user(space)
    room = BookableSpace.objects.create(makerspace=space, name='d13-r25d-room')
    start = timezone.now() + timedelta(days=1)
    user = space._d13_r25d_user
    space._d13_r25d_booking = Booking.objects.create(space=room, member=user, name='D13', email=user.email,
                                                     starts_at=start, ends_at=start + timedelta(hours=1))


def seed_kit(space):
    """One published consumable-only kit: the only shape that takes the `inventory.consumables` branch."""
    from apps.inventory.models_equipment_proposals import EquipmentKitTemplate, EquipmentKitVersion
    from tests.return_helpers import make_product
    seed_user(space)
    product = make_product(space, 'D13 r25d tin', is_consumable=True)
    lines = [{'product_id': product.pk, 'quantity_per_person': 1, 'kind': 'consumable'}]
    template = EquipmentKitTemplate.objects.create(makerspace=space, name='D13 r25d kit', published_for_contexts=True)
    EquipmentKitVersion.objects.create(template=template, version=1, name='D13 r25d kit', lines=lines)
    space._d13_r25d_kit = {'id': template.pk, 'version': 1}


def pending(space, **over):
    """`_create_pending` as the self intent: the actor is the borrower; a fresh operation id per call."""
    from uuid import uuid4
    from apps.hardware_requests.contextual_equipment_execution import _create_pending
    user = space._d13_r25d_user
    values = dict(makerspace_id=space.pk, actor=user, borrower=user, intent_kind='self', operation_id=uuid4(),
                  event_registration_id=None, booking_id=None, booking_token=None, borrower_id=None, items=[], kit=None,
                  requested_for='', pickup_from=None, pickup_until=None, waitlist_entry_id=None,
                  canonical_fields={'items': []})
    values.update(over)
    return _create_pending(**values)


def _gate_call(**over):
    return lambda space, key: gated(lambda: pending(space, **{k: v(space) for k, v in over.items()}), key)


def _membership_branch(space, key):
    """'admit' (membership on: the guest-lending admission) or 'account' (off: the plain active-account guard)."""
    from unittest import mock
    from apps.hardware_requests import contextual_equipment_execution as execution
    seen = []

    def record(name):
        def stop(*args, **kwargs):
            seen.append(name)
            raise CaseStop('stop after the branch')
        return stop
    with mock.patch.object(execution, 'admit_borrower', side_effect=record('admit')), \
            mock.patch.object(execution, 'require_active_account', side_effect=record('account')):
        try:
            pending(space)
        except Exception as exc:  # noqa: BLE001 - the recorded branch is the observation
            expected_answer(exc)
    return seen[0] if seen else 'none'


def _recorder(module, seen):
    from unittest import mock

    def safe(lines, products, makerspace_id, *, consumables_enabled, returnable_allowed):
        seen.append(bool(consumables_enabled))
        return True
    return mock.patch.object(module, 'public_safe', side_effect=safe)


def _consumables_pending(space, key):
    from apps.hardware_requests import contextual_equipment_execution as execution
    seen = []
    with _recorder(execution, seen):
        outcome = reach(lambda: pending(space, kit=space._d13_r25d_kit), key)
    return (seen[-1] if seen else None, outcome)


def _consumables_preflight(space, key):
    from apps.hardware_requests import contextual_equipment_service as service
    seen = []
    with _recorder(service, seen):
        outcome = reach(lambda: service._preflight_equipment(fresh(space), [], space._d13_r25d_kit), key)
    return (seen[-1] if seen else None, outcome)


def _consumables_expect(key, on):
    return (on, 'reached' if on else 'refused')


def seed_direct_loan(space):
    from apps.hardware_requests.models import HardwareRequest, PublicToolLoan
    seed_user(space)
    user = space._d13_r25d_user
    request = HardwareRequest.objects.create(makerspace=space, requester=user, requester_username=user.username, status='returned')
    space._d13_r25d_loan = PublicToolLoan.objects.create(
        makerspace=space, request=request, requester=user, target_type='direct', target_id=request.pk,
        target_label='D13 r25d drill', source=PublicToolLoan.Source.ADMIN_DIRECT,
        status=PublicToolLoan.Status.RETURNED)


def _direct_return(space, key):
    return http_gated(space, key, 'post', 'hardware_requests:direct-loan-return', (space._d13_r25d_loan.pk,), {})


CASES = {
    'r25d_pending_public_inventory': space_case(EXECUTION, '_create_pending', ('public_inventory',), _gate_call(), seed=seed_user),
    'r25d_pending_events': space_case(EXECUTION, '_create_pending', ('events',),
                                      _gate_call(event_registration_id=lambda s: s._d13_r25d_registration.pk),
                                      modules=('events',), seed=seed_registration),
    'r25d_pending_bookings': space_case(EXECUTION, '_create_pending', ('bookings',),
                                        _gate_call(booking_id=lambda s: s._d13_r25d_booking.pk),
                                        modules=('bookings',), seed=seed_booking),
    'r25d_pending_membership': value_case(EXECUTION, '_create_pending', ('membership',), _membership_branch,
                                          lambda key, on: 'admit' if on else 'account', modules=('membership',),
                                          seed=seed_user),
    'r25d_pending_consumables': value_case(EXECUTION, '_create_pending', ('feature:inventory.consumables',),
                                           _consumables_pending, _consumables_expect, features=('inventory.consumables',),
                                           seed=seed_kit),
    'r25d_pending_loans': space_case(EXECUTION, '_create_pending', ('feature:loans.enabled',),
                                     lambda space, key: gated(lambda: pending(space), 'feature:loans.enabled'),
                                     features=('loans.enabled',), modules=('request_workflow',), seed=seed_user),
    'r25d_preflight_consumables': value_case(SERVICE, '_preflight_equipment', ('feature:inventory.consumables',),
                                             _consumables_preflight, _consumables_expect, features=('inventory.consumables',),
                                             seed=seed_kit),
    'r25d_direct_return': space_case(HR + 'direct_loan_views.py', 'DirectLoanReturnView.post', ('feature:inventory.self_checkout',),
                                     _direct_return, features=('inventory.self_checkout',), seed=seed_direct_loan),
}
