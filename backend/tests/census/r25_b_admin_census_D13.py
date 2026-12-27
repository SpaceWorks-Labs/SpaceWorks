"""Round 22, lane B (`r25b`): `apps/admin_api` readers.

Same contract as rounds 15-21: the REAL reader runs for a `world` tenant on / off / restored (`reader_cycle`), and the case
reports what the reader answers. Where a hook line (`gate_local_action(before=...)`) only a staff actor without the action
reaches is the reader, the observation calls the real reader as that actor (`both` runs the superadmin too). Django is
imported lazily.
"""
from tests.census.r18_dual_census_D13 import both, dual_case, seed_member_staff
from tests.census.r18_support_census_D13 import (
    APPS, actor, fresh, gated, gated_any, member_row, ns, queried, request_of, seed_member, space_case, value_case,
)
from tests.census.r15_support_census_D13 import expected_answer

ADMIN = APPS + 'admin_api/'
MEMBERSHIP = ('membership',)


def _table(model_path):
    import importlib
    module, name = model_path.rsplit('.', 1)
    return getattr(importlib.import_module(module), name)._meta.db_table


def _passes(space, key):
    from apps.admin_api.search_sources_more import extra_hits
    return queried(lambda: extra_hits(actor(), fresh(space), 'zz', 5), _table('apps.makerspaces.models.GuestPass'))


def seed_product(space):
    from tests.return_helpers import make_product
    space._d13_r25b_product = make_product(space, 'd13 r25b toggle', is_consumable=False)


def _product_update(space, key):
    from apps.admin_api.serializers_inventory_products import InventoryProductAdminUpdateSerializer
    from apps.inventory.models import InventoryProduct
    product = InventoryProduct.objects.get(pk=space._d13_r25b_product.pk)
    return gated(lambda: InventoryProductAdminUpdateSerializer().update(
        product, {'is_consumable': not product.is_consumable}), key)


def seed_configured(space):
    from apps.makerspaces.models import MakerspaceMembershipSettings
    MakerspaceMembershipSettings.objects.update_or_create(makerspace=space, defaults={'configured': True})
    space._d13_r25b_count = 0


def _attach(space, key):
    """Whether the configured-admission branch (community admission) ran, instead of the legacy staff-track create."""
    from unittest import mock
    from apps.admin_api.services_staff import attach_staff_membership
    from apps.makerspaces.models import MakerspaceRole
    space._d13_r25b_count += 1
    role = MakerspaceRole.objects.get(makerspace=space, slug='member')
    with mock.patch('apps.makerspaces.membership_activation._activate_membership') as activate:
        activate.return_value = ns(pk=0)
        try:
            attach_staff_membership(actor=actor(), makerspace=fresh(space), username='d13-r25b-%s-%s' % (
                space.pk, space._d13_r25b_count), role=role)
        except Exception as exc:  # noqa: BLE001 - only which branch ran matters
            expected_answer(exc)
    return bool(activate.called)


def _stock_templates(space, key):
    from apps.admin_api.views_email_templates_common import _resolve_makerspace
    return gated_any(lambda: _resolve_makerspace(actor(), space.pk, 'stock'))


def _policy_space(space, key):
    from apps.admin_api.views_guest_pass_settings import _policy_space as policy_space
    return gated_any(lambda: policy_space(actor(), space.pk))


def seed_invitation(space):
    from apps.makerspaces.models import InvitationRequest
    seed_member_staff(space)
    space._d13_r25b_invitation = InvitationRequest.objects.create(makerspace=space)


def _invitation_row(space, key):
    from apps.admin_api.views_invitation_requests import _row
    return both(space, key, lambda user: _row(user, space._d13_r25b_invitation.pk))


def seed_grant(space):
    from apps.machines.models import MachineAccessGrant
    from tests.census.usage_world_census_D13 import machine
    seed_member(space)
    space._d13_r25b_machine = machine(space)[1]
    space._d13_r25b_grant = MachineAccessGrant.objects.create(
        makerspace=space, member=space._d13_member.user, machine=space._d13_r25b_machine,
        granted_at=__import__('django.utils.timezone', fromlist=['now']).now())


def _revoke(space, key):
    from apps.admin_api.views_machine_access import MachineAccessRevokeView
    return gated(lambda: MachineAccessRevokeView().post(request_of(), space._d13_r25b_grant.pk), key)


def seed_document(space):
    from apps.machines.models import MachineDocument
    from tests.census.usage_world_census_D13 import machine
    machine_row = machine(space)[1]
    space._d13_r25b_document = MachineDocument.objects.create(
        machine=machine_row, doc_type='manual', object_key='d13-r25b-doc-%s' % space.pk, original_filename='a.pdf',
        content_type='application/pdf', size_bytes=1)


def _document(space, key):
    from apps.admin_api.views_machine_documents import _resolved_document
    return gated(lambda: _resolved_document(actor(), space._d13_r25b_document.pk), key)


def seed_job(space):
    from tests.census.r17_more_census_D13 import seed_job as job
    job(space)


def _service_request(space, key):
    from apps.admin_api.views_machine_service_common import _manageable_request
    return gated(lambda: _manageable_request(actor(), space._d13_job.pk), key)


def seed_service_file(space):
    from apps.machines.models import ServiceRequestFile
    seed_job(space)
    space._d13_r25b_file = ServiceRequestFile.objects.create(
        makerspace=space, machine=space._d13_job.assigned_machine, kind='attachment',
        object_key='d13-r25b-file-%s' % space.pk, owner_user_id=actor().pk)


def _service_file(space, key):
    from apps.admin_api.views_machine_service_files import _manageable_file
    return gated(lambda: _manageable_file(actor(), space._d13_r25b_file.pk), key)


def _service_summaries(space, key):
    from unittest import mock
    from apps.admin_api.views_machines import _service_summaries as summaries
    from apps.machines.models import Machine
    machine_rows = list(Machine.objects.filter(makerspace=space).select_related('makerspace'))
    with mock.patch('apps.machines.service_queue_eta.machine_queue_summaries_for', return_value={'ok': 1}):
        return summaries(actor(), machine_rows)


def seed_machine_world(space):
    from tests.census.usage_world_census_D13 import machine
    machine(space)


def _verifier(space, key):
    from apps.admin_api.views_member_capabilities import _membership_for_verifier
    return gated(lambda: _membership_for_verifier(space._d13_staff, space._d13_member.pk), key)


def seed_member_and_staff(space):
    seed_member(space)
    seed_member_staff(space)


def seed_term(space):
    from decimal import Decimal
    from apps.makerspaces.models import MembershipPlan
    from apps.makerspaces.membership_plan_services import create_term
    seed_member_and_staff(space)
    plan = MembershipPlan.objects.create(makerspace=space, name='d13 r25b plan', interval='monthly',
                                         amount=Decimal('0.00'), currency='usd')
    space._d13_r25b_term = create_term(actor(), member_row(space), plan, starts_at=None)


def _term_cancel(space, key):
    from apps.admin_api.views_membership_plans import MembershipTermCancelView
    return gated(lambda: MembershipTermCancelView().post(ns(user=space._d13_staff), space._d13_r25b_term.pk), key)


def _term_list(space, key):
    from apps.admin_api.views_membership_plans import MembershipTermListCreateView
    return gated(lambda: MembershipTermListCreateView().get(ns(user=space._d13_staff), member_row(space).pk), key)


def _term_renewal(space, key):
    from apps.admin_api.views_membership_renewal_approval import MembershipTermApproveRenewalView
    return gated(lambda: MembershipTermApproveRenewalView().post(ns(user=space._d13_staff), space._d13_r25b_term.pk), key)


def _stripe_onboarding(space, key):
    from unittest import mock
    from apps.admin_api import views_payment_settings as views
    with mock.patch.object(views, 'hosts_other_spaces', return_value=True), \
            mock.patch.object(views, 'create_onboarding', return_value='https://connect.example.test/x'):
        # gate_local_action(before=require_module) reads the switch on line 132 only for standing staff without the action;
        # the second read (line 134) is the superadmin's: run the real view once as each, as the r18 dual cases do.
        return both(space, key, lambda user: views.StripeConnectOnboardingView().post(ns(user=user), space.pk))


def seed_delegate(space):
    from tests.census.r18_support_census_D13 import made_staff
    made_staff(space, 'machine_manager')


def _recipient_access(space, key):
    from apps.admin_api.views_recipient_rules import _access
    try:
        _access(ns(user=space._d13_staff), space.pk)
    except Exception as exc:  # noqa: BLE001 - the refusal IS the answer
        expected_answer(exc)
        return 'denied'
    return 'allowed'


def seed_admission_fee(space):
    from decimal import Decimal
    from apps.makerspaces.models import MakerspaceMembershipSettings
    MakerspaceMembershipSettings.objects.update_or_create(makerspace=space, defaults={
        'configured': False, 'join_mode': 'approval', 'joining_fee': Decimal('5.00')})


def _walk_in_read(space, key):
    from decimal import Decimal
    from unittest import mock
    from apps.admin_api import views_walk_in as views
    real = views.public_admission_payload

    def with_fee(makerspace):
        payload = real(makerspace)
        payload['joining_fee'] = Decimal('5.00')
        return payload
    with mock.patch.object(views, 'public_admission_payload', with_fee):
        return float(views.WalkInMemberCreateView().get(ns(user=actor()), space.pk).data['joining_fee'])


CASES = {
    'r25b_search_passes': space_case(ADMIN + 'search_sources_more.py', 'extra_hits', ('feature:membership.guest_passes',),
                                     _passes, modules=MEMBERSHIP, features=('membership.guest_passes',)),
    'r25b_product_consumable': space_case(ADMIN + 'serializers_inventory_products.py',
                                          'InventoryProductAdminUpdateSerializer.update',
                                          ('feature:inventory.consumables',), _product_update,
                                          features=('inventory.consumables',), seed=seed_product),
    'r25b_attach_staff': value_case(ADMIN + 'services_staff.py', 'attach_staff_membership', MEMBERSHIP, _attach,
                                    lambda key, on: on, modules=MEMBERSHIP, seed=seed_configured),
    'r25b_stock_templates_inventory': space_case(ADMIN + 'views_email_templates_common.py', '_resolve_makerspace',
                                                 ('feature:inventory.tobuy',), _stock_templates,
                                                 features=('inventory.tobuy',)),
    'r25b_stock_templates_machines': space_case(ADMIN + 'views_email_templates_common.py', '_resolve_makerspace',
                                                ('feature:machines.tobuy',), _stock_templates,
                                                modules=('machines',), features=('machines.tobuy',)),
    'r25b_policy_space_membership': space_case(ADMIN + 'views_guest_pass_settings.py', '_policy_space', MEMBERSHIP,
                                               _policy_space),
    'r25b_policy_space_presence': space_case(ADMIN + 'views_guest_pass_settings.py', '_policy_space', ('presence',),
                                             _policy_space),
    'r25b_invitation_row': dual_case(ADMIN + 'views_invitation_requests.py', '_row', MEMBERSHIP, _invitation_row,
                                     modules=MEMBERSHIP, seed=seed_invitation),
    'r25b_machine_revoke': space_case(ADMIN + 'views_machine_access.py', 'MachineAccessRevokeView.post', ('machines',),
                                      _revoke, seed=seed_grant),
    'r25b_machine_document': space_case(ADMIN + 'views_machine_documents.py', '_resolved_document', ('machines',),
                                        _document, seed=seed_document),
    'r25b_service_request': space_case(ADMIN + 'views_machine_service_common.py', '_resolve_request',
                                       ('machine_service',), _service_request, modules=('machines', 'machine_service'),
                                       seed=seed_job),
    'r25b_service_file': space_case(ADMIN + 'views_machine_service_files.py', '_manageable_file', ('machine_service',),
                                    _service_file, modules=('machines', 'machine_service'), seed=seed_service_file),
    'r25b_service_summaries': value_case(ADMIN + 'views_machines.py', '_service_summaries', ('machine_service',),
                                         _service_summaries, lambda key, on: {'ok': 1} if on else {},
                                         modules=('machines', 'machine_service'), seed=seed_machine_world),
    'r25b_verifier': space_case(ADMIN + 'views_member_capabilities.py', '_membership_for_verifier', MEMBERSHIP,
                                _verifier, modules=MEMBERSHIP, seed=seed_member_and_staff),
    'r25b_term_cancel': space_case(ADMIN + 'views_membership_plans.py', 'MembershipTermCancelView.post', MEMBERSHIP,
                                   _term_cancel, modules=MEMBERSHIP, seed=seed_term),
    'r25b_term_list': space_case(ADMIN + 'views_membership_plans.py', 'MembershipTermListCreateView._membership', MEMBERSHIP,
                                 _term_list, modules=MEMBERSHIP, seed=seed_term),
    'r25b_term_renewal': space_case(ADMIN + 'views_membership_renewal_approval.py',
                                    'MembershipTermApproveRenewalView.post', MEMBERSHIP, _term_renewal,
                                    modules=MEMBERSHIP, seed=seed_term),
    'r25b_stripe_onboarding': dual_case(ADMIN + 'views_payment_settings.py', 'StripeConnectOnboardingView.post',
                                        ('payments',), _stripe_onboarding, seed=seed_member_staff),
    'r25b_recipient_access': value_case(ADMIN + 'views_recipient_rules.py', '_access',
                                        ('feature:notifications.delegated_recipients',), _recipient_access,
                                        lambda key, on: 'allowed' if on else 'denied', modules=('machines', 'notifications'),
                                        features=('notifications.delegated_recipients',), seed=seed_delegate),
    'r25b_walk_in_read': value_case(ADMIN + 'views_walk_in.py', 'WalkInMemberCreateView.get', MEMBERSHIP, _walk_in_read,
                                    lambda key, on: 5.0 if on else 0.0, modules=MEMBERSHIP,
                                    seed=seed_admission_fee),
}
