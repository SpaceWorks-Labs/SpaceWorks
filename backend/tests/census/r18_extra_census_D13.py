"""Round 18 (part d): row-bound guards, serializers and refusal-code readers.

Each case seeds exactly the row its reader looks up (a product, a box, a pool, a member) and then runs the REAL reader
for the toggled switch. Gate readers answer the typed switch refusal; the two renewal / registration-access readers
answer a different refusal code (or none) with the module on and off, which is their documented contract.
"""
from tests.census.r18_dual_census_D13 import both, dual_case, seed_member_staff  # noqa: F401
from tests.census.r18_support_census_D13 import (
    APPS, feat, actor, branch, event_row, fresh, gated, http_gated, member_row, ns, request_of, seed_member, seed_person,
    space_case, value_case,
)
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES


def seed_product(space):
    from tests.return_helpers import make_product
    space._d13_product = make_product(space, 'd13-r18-product')


def seed_box(space):
    from tests.return_helpers import make_box
    space._d13_box = make_box(space, 'd13-r18-box')


def seed_pool_and_staff(space):
    from apps.machines.models import MachineConsumablePool
    from tests.census.usage_world_census_D13 import machine
    target = machine(space)[1]
    space._d13_pool = MachineConsumablePool.objects.create(
        makerspace=space, machine=target, material='PLA', unit='grams', initial_grams=1000, remaining_grams=500,
        low_threshold_grams=600)
    seed_member_staff(space)


def seed_member_event(space):
    from tests.events.checkin_helpers import make_event
    seed_member(space)
    space._d13_event = make_event(space, registration_audience='members')


def _own_membership(space, key):
    from apps.makerspaces.self_service_access import own_membership
    return gated(lambda: own_membership(space._d13_member.user, space.pk), key)


def _card_issue(space, key):
    from django.db import transaction
    from apps.card_designs.staff_card_services import issue

    def run():
        with transaction.atomic():
            issue(actor(), member_row(space))
    return gated(run, key)


def _template_live(space, key):
    from apps.integrations.notification_catalog_money import template_live
    return bool(template_live(fresh(space), 'events', 'reimb_d13'))


def _renewal(space, key):
    from django.utils import timezone
    from apps.hardware_requests.renewal_workflow import MakerspaceLoanPolicy, check_renewal
    policy = MakerspaceLoanPolicy.for_makerspace(fresh(space))
    policy.loan_renewal_mode = MakerspaceLoanPolicy.RenewalMode.AUTO
    loan = ns(status=ACTIVE_LOAN_STATUSES[0], return_due_at=timezone.now(), requester=space._d13_person,
              makerspace=fresh(space), makerspace_id=space.pk, pk=0, renewal_count=0)
    try:
        check_renewal(loan, policy, actor=actor(), staff=True)
    except Exception as exc:  # noqa: BLE001 - the refusal code is the observation
        detail = getattr(exc, 'detail', None)
        return 'membership_required' if isinstance(detail, dict) and detail.get('code') == 'membership_required' else 'other'
    return 'other'


def _warranty(host):
    def call(space, key):
        from apps.warranty.access import enforce
        warranty = ns(machine_id=None, asset_id=1 if host == 'asset' else None, makerspace_id=space.pk)
        return gated(lambda: enforce(actor(), warranty), key)
    return call


def _tax_put(space, key):
    from django.urls import reverse
    response = space._d13_settings_client.put(reverse('billing-tax', args=(space.pk,)), {}, format='json',
                                              HTTP_X_MAKERSPACE_ID=str(space.pk))
    assert response.status_code < 500, response.status_code
    refused = response.status_code == 409 and getattr(response, 'data', {}).get('code') == 'tax_not_enabled'
    return 'refused' if refused else 'reached'


def _submit(space, key):
    return http_gated(space, key, 'post', 'hardware_requests:request-submit', (space.slug,), {})


def _registration_access(space, key):
    from apps.events.registration_access import require_registration_access
    return branch(lambda: require_registration_access(event_row(space), space._d13_member.user))


def _product_image(space, key):
    from apps.admin_api.views_inventory_images import InventoryProductImageView
    return gated(lambda: InventoryProductImageView()._product(request_of(), space._d13_product.pk), key)


def _quantity_adjust(space, key):
    from apps.admin_api.views_inventory_products import InventoryQuantityAdjustmentView
    return gated(lambda: InventoryQuantityAdjustmentView().post(request_of(), space._d13_product.pk), key)


def _serializer(kind, values):
    def call(space, key):
        from apps.admin_api import serializers_inventory_products as module
        if kind == 'create':
            serializer = module.InventoryProductAdminCreateSerializer()
            return gated(lambda: serializer.create({'makerspace': fresh(space), **values}), key)
        serializer = module.InventoryProductAdminUpdateSerializer()
        return gated(lambda: serializer.update(space._d13_product, dict(values)), key)
    return call


def _box_kit(space, key):
    from apps.boxes.serializers import BoxSerializer
    return gated(lambda: BoxSerializer().update(space._d13_box, {'kit_components': []}), key)


def _pool(space, key):
    from apps.admin_api.views_machine_service_printer import _pool as resolve
    return both(space, key, lambda user: resolve(user, space._d13_pool.pk))


def seed_member_and_staff(space):
    seed_member(space)
    seed_member_staff(space)


def seed_registration(space):
    from tests.events.checkin_helpers import make_event, register
    seed_member(space)
    space._d13_event = make_event(space)
    space._d13_registration = register(space._d13_event, space._d13_member.user)


def seed_direct_loan(space):
    from tests.accounts.deletion_factories import loan
    from tests.census.usage_world_census_D13 import person
    space._d13_loan = loan(person('d13-r18-borrower'), space)


def _scoped_row(space, key):
    from apps.admin_api.views_membership_l4_common import scoped_row
    from apps.makerspaces.models import MakerspaceMembership
    feature = 'titles' if key == 'membership' else feat(key).removeprefix('membership.')
    return both(space, key, lambda user: scoped_row(user, MakerspaceMembership.objects.all(), space._d13_member.pk,
                                                    feature))


def _member_equipment(space, key):
    from apps.events.equipment_desk import member_equipment
    return member_equipment(space._d13_member.user, fresh(space), space._d13_registration.pk)


def _equipment_gate(space, key):
    from apps.events.equipment_desk import member_equipment
    return gated(lambda: member_equipment(space._d13_member.user, fresh(space), space._d13_registration.pk), key)


def _request_actor(space, key):
    from apps.hardware_requests.loan_context_access import require_request_actor
    return gated(lambda: require_request_actor(actor(), space._d13_loan.request), key)


KIT = 'feature:loans.kit_checklist'
L4 = ('feature:membership.admission_tools', 'feature:membership.erasure', 'feature:membership.titles', 'membership')
CONSUMABLES = 'feature:inventory.consumables'
ADMIN = APPS + 'admin_api/serializers_inventory_products.py'
CASES = {
    'r18_own_membership': space_case(APPS + 'makerspaces/self_service_access.py', 'own_membership',
                                     ('member_accounts',), _own_membership, modules=('membership',),
                                     features=('membership.self_service',), seed=seed_member),
    'r18_card_issue': space_case(APPS + 'card_designs/staff_card_services.py', 'issue', ('membership',), _card_issue,
                                 seed=seed_member),
    'r18_template_live': value_case(APPS + 'integrations/notification_catalog_money.py', 'template_live',
                                    ('event_reimbursements', 'events'), _template_live,
                                    modules=('events', 'event_reimbursements')),
    'r18_renewal': value_case(APPS + 'hardware_requests/renewal_workflow.py', 'check_renewal', ('membership',),
                              _renewal, lambda key, on: 'membership_required' if on else 'other', seed=seed_person),
    'r18_warranty_asset': space_case(APPS + 'warranty/access.py', 'enforce', ('staff_admin',), _warranty('asset')),
    'r18_warranty_machine': space_case(APPS + 'warranty/access.py', 'enforce', ('machine_service',),
                                       _warranty('machine')),
    'r18_tax_put': space_case(APPS + 'payments/views_tax.py', 'TaxSettingsView.put', ('feature:billing.tax',),
                              _tax_put, features=('billing.tax',)),
    'r18_request_submit': space_case(APPS + 'hardware_requests/public_request_views.py', 'RequestSubmitView.post',
                                     ('feature:loans.enabled',), _submit, features=('loans.enabled',),
                                     modules=('request_workflow',)),
    'r18_registration_access': value_case(APPS + 'events/registration_access.py', 'require_registration_access',
                                          ('member_accounts', 'membership'), _registration_access,
                                          lambda key, on: 'ok' if on else 'raised', modules=('events', 'membership'),
                                          seed=seed_member_event),
    'r18_product_image': space_case(APPS + 'admin_api/views_inventory_images.py', 'InventoryProductImageView._product',
                                    ('public_inventory',), _product_image, seed=seed_product),
    'r18_quantity_adjust': space_case(APPS + 'admin_api/views_inventory_products.py',
                                      'InventoryQuantityAdjustmentView.post', ('public_inventory',), _quantity_adjust,
                                      seed=seed_product),
    'r18_create_kit': space_case(ADMIN, 'InventoryProductAdminCreateSerializer.create', (KIT,),
                                 _serializer('create', {'kit_components': [1]}), modules=('staff_admin',),
                                 features=('loans.kit_checklist',)),
    'r18_create_consumable': space_case(ADMIN, 'InventoryProductAdminCreateSerializer.create', (CONSUMABLES,),
                                        _serializer('create', {'is_consumable': True}), modules=('staff_admin',),
                                        features=('inventory.consumables',)),
    'r18_update_kit': space_case(ADMIN, 'InventoryProductAdminUpdateSerializer.update', (KIT,),
                                 _serializer('update', {'kit_components': []}), modules=('staff_admin',),
                                 features=('loans.kit_checklist',), seed=seed_product),
    'r18_update_consumable': space_case(ADMIN, 'InventoryProductAdminUpdateSerializer.update', (CONSUMABLES,),
                                        _serializer('update', {'is_consumable': True}), modules=('staff_admin',),
                                        features=('inventory.consumables',), seed=seed_product),
    'r18_box_kit': space_case(APPS + 'boxes/serializers.py', 'BoxSerializer.update', (KIT,), _box_kit,
                              modules=('containers',), features=('loans.kit_checklist',), seed=seed_box),
    'r18_pool': dual_case(APPS + 'admin_api/views_machine_service_printer.py', '_pool', ('machine_service',), _pool,
                          modules=('machines',), seed=seed_pool_and_staff),
    **{'r18_scoped_row_' + key.replace('feature:membership.', ''): dual_case(
        APPS + 'admin_api/views_membership_l4_common.py', 'scoped_row', (key,), _scoped_row, modules=('membership',),
        features=() if key == 'membership' else (key.removeprefix('feature:'),), seed=seed_member_and_staff)
        for key in L4},
    'r18_equipment_gates': space_case(APPS + 'events/equipment_desk.py', 'member_equipment',
                                      ('request_workflow', 'feature:loans.enabled'), _equipment_gate,
                                      modules=('events', 'request_workflow'), features=('loans.enabled',),
                                      seed=seed_registration),
    'r18_equipment_public': value_case(APPS + 'events/equipment_desk.py', 'member_equipment', ('public_inventory',),
                                       lambda space, key: _member_equipment(space, key)['can_request'],
                                       modules=('events', 'request_workflow'), features=('loans.enabled',),
                                       seed=seed_registration),
    'r18_request_actor_loan': space_case(APPS + 'hardware_requests/loan_context_access.py', 'require_request_actor',
                                         ('feature:inventory.self_checkout',), _request_actor,
                                         modules=('request_workflow',), features=('inventory.self_checkout',),
                                         seed=seed_direct_loan),
}
