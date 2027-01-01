"""Round 18 (part a): readers whose switch is read on TWO lines, one only a local-staff actor reaches.

Each of these guards is `gate_local_action(..., before=<switch guard>)` followed by the switch guard itself: the line in
the `before=` hook runs only for staff holding standing without the action (the typed 404 answers ahead of the 403),
the second line only for an actor who holds the action (the superadmin). The case calls the REAL reader once as each
actor and reports both answers: ('reached', 'reached') while the switch is on (403 / the body) and ('refused',
'refused') while it is off, so every discovered line and its switch operand runs in every phase.
"""
from tests.census.r18_support_census_D13 import (
    APPS, D, actor, feat, gated, made_event, made_staff, ns, space_case,
)


def both(space, key, run):
    return (gated(lambda: run(space._d13_staff), key), gated(lambda: run(actor()), key))


def both_expect(key, on):
    return ('reached', 'reached') if on else ('refused', 'refused')


def dual_case(path, function, keys, call, modules=(), features=(), seed=None):
    return D((path, function), tuple(keys), call, both_expect, modules=tuple(modules), features=tuple(features),
             seed=seed)


def seed_member_staff(space):
    made_staff(space, 'technician')


def seed_event_staff(space):
    made_event(space)
    made_staff(space, 'technician')


def seed_machine_staff(space):
    from tests.census.r15_support_census_D13 import seed_machine
    seed_machine(space)
    made_staff(space, 'technician')


def _action_space(space, key):
    from apps.accounts import rbac
    from apps.payments.l5_gates import action_space
    return both(space, key, lambda user: action_space(ns(user=user), space.pk, rbac.Action.RECORD_PAYMENT, feat(key)))


def _finance_space(space, key):
    from apps.payments.l5_gates import finance_space
    return both(space, key, lambda user: finance_space(ns(user=user), space.pk))


def _local_space(space, key):
    # The categories list and create read public_inventory only through this shared gate (f45b43960, 2d4979959).
    from apps.accounts import rbac
    from apps.admin_api.permissions import gate_local_space
    return both(space, key, lambda user: gate_local_space(user, rbac.Action.VIEW_INVENTORY, space.pk, key))


def _staff_desk(space, key):
    from apps.events.equipment_desk import staff_desk
    return both(space, key, lambda user: staff_desk(user, space.pk, space._d13_event.pk))


def _planning_event(space, key):
    from apps.events.equipment_window import planning_event
    return both(space, key, lambda user: planning_event(user, space.pk, space._d13_event.pk))


def _picker(space, key):
    from apps.events.views_equipment_picker import EventEquipmentProductsView
    return both(space, key, lambda user: EventEquipmentProductsView().get(ns(user=user, query_params={}), space.pk, space._d13_event.pk))


def _return_policy(space, key):
    from apps.admin_api.views_loan_policy import ReturnPolicyView
    return both(space, key, lambda user: ReturnPolicyView()._makerspace(ns(user=user), space.pk))


def _machine_publicity(space, key):
    from apps.admin_api.views_machine_publicity import MachinePublicityView
    from apps.machines.models import Machine
    pk = Machine.objects.get(makerspace=space).pk
    return both(space, key, lambda user: MachinePublicityView()._resolve(user, pk))


def _direct_action(space, key):
    from apps.accounts import rbac
    from apps.hardware_requests.direct_loan_views import _makerspace_for_action
    return gated(lambda: _makerspace_for_action(space._d13_staff, rbac.Action.ISSUE_DIRECT_LOAN, space.pk), key)


def _card_space(space, key):
    from apps.card_designs.authority import space_for
    return gated(lambda: space_for(actor(), space.pk), key)


BILLING = ('billing.collection_sheet', 'billing.disputes', 'billing.offline_claims', 'billing.pay_links')
LOANS = ('feature:loans.enabled',)
CASES = {
    **{'r18_action_space_' + name.split('.')[1]: dual_case(
        APPS + 'payments/l5_gates.py', 'action_space', ('feature:' + name,), _action_space, features=(name,),
        seed=seed_member_staff) for name in BILLING},
    'r18_finance_space': dual_case(APPS + 'payments/l5_gates.py', 'finance_space', ('feature:finance.ledger',),
                                   _finance_space, features=('finance.ledger',), seed=seed_member_staff),
    'r18_local_space': dual_case(APPS + 'admin_api/permissions.py', 'gate_local_space', ('public_inventory',),
                                 _local_space, seed=seed_member_staff),
    'r18_staff_desk': dual_case(APPS + 'events/equipment_desk.py', 'staff_desk', LOANS, _staff_desk,
                                modules=('events', 'request_workflow'), features=('loans.enabled',),
                                seed=seed_event_staff),
    'r18_planning_event': dual_case(APPS + 'events/equipment_window.py', 'planning_event', LOANS, _planning_event,
                                    modules=('events', 'request_workflow'), features=('loans.enabled',),
                                    seed=seed_event_staff),
    'r18_picker': dual_case(APPS + 'events/views_equipment_picker.py', 'EventEquipmentProductsView.get', LOANS,
                            _picker, modules=('events', 'request_workflow'), features=('loans.enabled',),
                            seed=seed_event_staff),
    'r18_return_policy': dual_case(APPS + 'admin_api/views_loan_policy.py', 'ReturnPolicyView._makerspace',
                                   ('request_workflow',), _return_policy, seed=seed_member_staff),
    'r18_machine_publicity': dual_case(APPS + 'admin_api/views_machine_publicity.py', 'MachinePublicityView._resolve',
                                       ('machines',), _machine_publicity, seed=seed_machine_staff),
    'r18_direct_action': space_case(APPS + 'hardware_requests/direct_loan_views.py', '_makerspace_for_action',
                                    ('feature:inventory.self_checkout',), _direct_action,
                                    features=('inventory.self_checkout',), seed=seed_member_staff),
    'r18_card_space': space_case(APPS + 'card_designs/authority.py', 'space_for.module_guard', ('membership',),
                                 _card_space),
}
