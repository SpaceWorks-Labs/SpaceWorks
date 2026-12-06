"""Round 16: gate-first readers (admin views, public tool / donation views, payments queues, kiosk, exports, plan rules)."""
from tests.census.r16_support_census_D13 import (
    actor, empty_list, feat, fresh, gated, gated_any, http_gated, invalid, not_found, request_of, seed_event, space_case,
    stand_in,
)

APPS = 'apps/'


def _http(method, route, args=lambda space: (), data=None):
    def call(space, key):
        return http_gated(space, key, method, route, args(space), data)
    return call


def _pk(space):
    return (space.pk,)


def _slug(space):
    return (space.slug,)


def _admission_space(space, key):
    from apps.admin_api.views_membership_admission import AdminMembershipAdmissionView
    return gated(lambda: AdminMembershipAdmissionView()._space(request_of(), space.pk), key)


def _perform_create(view_class):
    def call(space, key):
        view = view_class()
        view.kwargs = {'makerspace_id': space.pk}
        view.request = request_of()
        return gated(lambda: view.perform_create(None), key)
    return call


def _category_create(space, key):
    from apps.admin_api.views_categories import CategoryListCreateView
    return _perform_create(CategoryListCreateView)(space, key)


def _product_create(space, key):
    from apps.admin_api.views_inventory_products import InventoryListCreateView
    return _perform_create(InventoryListCreateView)(space, key)


def _invitation_authority(space, key):
    from apps.accounts.services_staff_invitations import authority
    return gated(lambda: authority(actor(), fresh(space)), key)


def _box_update(space, key):
    from apps.boxes.serializers import BoxSerializer
    return gated(lambda: BoxSerializer().update(stand_in(space, pk=0), {}), key)


def _loan_member_space(space, key):
    from apps.hardware_requests.loan_depth_views import _member_space
    return gated(lambda: _member_space(request_of(), space.pk, gated=True), key)


def _waitlist_join(space, key):
    from apps.hardware_requests.waitlist import join
    return gated(lambda: join(actor(), stand_in(space), 1), key)


def _claim_decision(space, key):
    from apps.payments.views_area_queue import _ClaimDecision
    return gated(lambda: _ClaimDecision().claim_in_queue(request_of(), space.pk, 0), key)


def _kiosk_locked(space, key):
    from django.db import transaction
    from apps.makerspaces.kiosk_station_services import _locked_kiosk_station

    def run():
        with transaction.atomic():
            _locked_kiosk_station(stand_in(space, pk=0))
    return gated(run, key)


def _signed_download(space, key):
    from apps.data_export.subject_services import signed_download
    return gated(lambda: signed_download(stand_in(space), actor()), key)


def _locked_membership(space, key):
    from django.db import transaction
    from apps.makerspaces.membership_self_service import _locked_membership

    def run():
        with transaction.atomic():
            _locked_membership(actor(), space.pk)
    return gated(run, key)


def _machine_use_event(space, key):
    from apps.events.models import Event
    from apps.events.views_machine_use_event import _event
    event = Event.objects.get(makerspace=space)
    return gated(lambda: _event(request_of(), space.pk, event.pk, 'manage_registrations'), key)


def _saved_view(space, key):
    from apps.operations.saved_view_events import authorize
    return gated(lambda: authorize(actor(), fresh(space), 'event_guests', {'event': 1}), key)


def _calendar_feed_space(space, key):
    from apps.maintenance.calendar_feed import feed_space
    return gated(lambda: feed_space(actor(), space.pk), key)


PLAN_FIELDS = {'plan_rules': 'plan_type', 'public_plans': 'is_public', 'join_photo': 'join_photo',
               'join_contact_fields': 'join_phone'}


def _plan_gate(space, key):
    from apps.admin_api import serializers_membership_plan_rules as rules
    name = feat(key).removeprefix('membership.') if key != 'membership' else 'plan_rules'
    fields = {'plan_rules': rules.RULE_FIELDS, 'public_plans': rules.PUBLIC_FIELDS, 'join_photo': rules.PHOTO_FIELDS,
              'join_contact_fields': rules.CONTACT_FIELDS}[name]
    attrs = {PLAN_FIELDS[name]: 'd13-changed'}
    from types import SimpleNamespace
    run = lambda: rules._gate(fresh(space), attrs, fields, name, SimpleNamespace())  # noqa: E731
    return gated_any(run) if key == 'membership' else gated(run, key)


def _plan_sac(space, key):
    from apps.admin_api.serializers_membership_plans import MembershipPlanSerializer
    serializer = MembershipPlanSerializer(context={'makerspace': fresh(space)})
    return invalid(lambda: serializer.validate_sac_code('998599'))


def _event_default(space, key):
    from apps.admin_api.serializers_makerspace_mutations import MakerspaceMutationMixin
    values = {'event_default_registration_audience': 'participating_organizations'}
    return invalid(lambda: MakerspaceMutationMixin()._validate_event_default(fresh(space), values))


def _issue_expectations(space, key):
    from apps.hardware_requests.kit_checklists import issue_expectations
    return empty_list(lambda: issue_expectations(stand_in(space)))


def _subject_makerspace(space, key):
    from tests.census.r15_services_census_D13 import _subject_makerspace as call
    return call(space, key)


def _subject_create(space, key):
    from tests.census.r15_services_census_D13 import _subject_create as call
    return call(space, key)


def _timing_update(space, key):
    from apps.integrations.timing_settings import update_policy
    return gated(lambda: update_policy(actor(), fresh(space), {}), key)


def _machines_now(space, key):
    return not_found(space, 'get', 'public-machines-now', (space.slug,))


CASES = {
    'r16_membership_admission': space_case(APPS + 'admin_api/views_membership_admission.py',
                                           'AdminMembershipAdmissionView._space', ('membership',), _admission_space),
    'r16_category_create': space_case(APPS + 'admin_api/views_categories.py', 'CategoryListCreateView.perform_create',
                                      ('public_inventory',), _category_create),
    'r16_product_create': space_case(APPS + 'admin_api/views_inventory_products.py',
                                     'InventoryListCreateView.perform_create', ('public_inventory',), _product_create),
    'r16_payment_settings': space_case(APPS + 'admin_api/views_payment_settings.py',
                                       'MakerspacePaymentSettingsView.patch', ('payments',),
                                       _http('patch', 'admin-makerspace-payment-settings', _pk,
                                             {'provider': 'd13-unknown'})),
    'r16_stripe_onboard': space_case(APPS + 'admin_api/views_payment_settings.py', 'StripeConnectOnboardingView.post',
                                     ('payments',), _http('post', 'admin-makerspace-payment-connect-onboard', _pk)),
    'r16_invitation_authority': space_case(APPS + 'accounts/services_staff_invitations.py', 'authority',
                                           ('email', 'feature:staff.invitations'), _invitation_authority,
                                           modules=('email',), features=('staff.invitations',)),
    'r16_invitation_list': space_case(APPS + 'accounts/views_staff_invitations.py', 'StaffInvitationListView.get',
                                      ('feature:staff.invitations',), _http('get', 'admin-staff-invitations', _pk),
                                      modules=('email',), features=('staff.invitations',)),
    'r16_box_update': space_case(APPS + 'boxes/serializers.py', 'BoxSerializer.update', ('containers',), _box_update),
    'r16_loan_member_space': space_case(APPS + 'hardware_requests/loan_depth_views.py', '_member_space',
                                        ('feature:loans.enabled',), _loan_member_space, features=('loans.enabled',)),
    'r16_waitlist_join': space_case(APPS + 'hardware_requests/waitlist.py', 'join', ('feature:loans.enabled',),
                                    _waitlist_join, features=('loans.enabled',)),
    'r16_borrowing_history': space_case(APPS + 'hardware_requests/member_history_views.py',
                                        'MemberBorrowingHistoryView.get_queryset', ('feature:loans.enabled',),
                                        _http('get', 'hardware_requests:member-borrowing-history', _pk), features=('loans.enabled',)),
    'r16_tool_checkout': space_case(APPS + 'hardware_requests/self_checkout_views.py', 'PublicToolCheckoutView.post',
                                    ('feature:inventory.self_checkout',), _http('post', 'hardware_requests:public-tool-checkout', _slug),
                                    features=('inventory.self_checkout',)),
    'r16_tool_evidence': space_case(APPS + 'hardware_requests/self_checkout_views.py',
                                    'PublicToolEvidenceUploadUrlView.post', ('feature:inventory.self_checkout',),
                                    _http('post', 'hardware_requests:public-tool-evidence-url', _slug),
                                    features=('inventory.self_checkout',)),
    'r16_tool_return': space_case(APPS + 'hardware_requests/self_checkout_views.py', 'PublicToolReturnView.post',
                                  ('feature:inventory.self_checkout',), _http('post', 'hardware_requests:public-tool-return', _slug),
                                  features=('inventory.self_checkout',)),
    'r16_tool_checklist': space_case(APPS + 'hardware_requests/kit_views.py', 'MemberKitPreviewView.post',
                                     ('feature:inventory.self_checkout',), _http('post', 'hardware_requests:public-tool-checklist', _slug),
                                     features=('inventory.self_checkout',)),
    'r16_area_claims': space_case(APPS + 'payments/views_area_queue.py', 'AreaClaimListView.get',
                                  ('feature:billing.offline_claims',), _http('get', 'payment-area-claims', _pk),
                                  features=('billing.offline_claims',)),
    'r16_area_pay_link': space_case(APPS + 'payments/views_area_queue.py', 'AreaPayLinkView.post',
                                    ('feature:billing.pay_links',),
                                    _http('post', 'payment-area-pay-link', lambda space: (space.pk, 1)),
                                    features=('billing.pay_links',)),
    'r16_claim_in_queue': space_case(APPS + 'payments/views_area_queue.py', '_ClaimDecision.claim_in_queue',
                                     ('feature:billing.offline_claims',), _claim_decision,
                                     features=('billing.offline_claims',)),
    'r16_linked_finance': space_case(APPS + 'payments/views_event_linked_finance.py', 'EventLinkedFinanceView.get',
                                     ('events',), _http('get', 'finance-event-linked', lambda space: (space.pk, 1))),
    'r16_pledge_create': space_case(APPS + 'payments/donations/views_public.py', 'PledgeCreateView.post',
                                    ('feature:finance.recurring_donations',),
                                    _http('post', 'public-donation-pledges', _slug),
                                    features=('finance.donations', 'finance.recurring_donations')),
    'r16_kiosk_locked': space_case(APPS + 'makerspaces/kiosk_station_services.py', '_locked_kiosk_station',
                                   ('feature:inventory.kiosk',), _kiosk_locked, features=('inventory.kiosk',)),
    'r16_signed_download': space_case(APPS + 'data_export/subject_services.py', 'signed_download',
                                      ('feature:membership.self_export', 'member_accounts'), _signed_download,
                                      modules=('membership', 'member_accounts'), features=('membership.self_export',)),
    'r16_locked_membership': space_case(APPS + 'makerspaces/membership_self_service.py', '_locked_membership',
                                        ('member_accounts',), _locked_membership, modules=('membership',),
                                        features=('membership.self_service',)),
    'r16_machine_use_event': space_case(APPS + 'events/views_machine_use_event.py', '_event', ('machines',),
                                        _machine_use_event, modules=('events',), seed=seed_event),
    'r16_saved_view': space_case(APPS + 'operations/saved_view_events.py', 'authorize',
                                 ('feature:events.event_saved_views',), _saved_view, modules=('events',),
                                 features=('events.event_saved_views',)),
    'r16_calendar_feed': space_case(APPS + 'maintenance/calendar_feed.py', 'feed_space',
                                    ('feature:maintenance.calendar_feed',), _calendar_feed_space,
                                    features=('maintenance.calendar_feed',)),
    'r16_plan_gate': space_case(APPS + 'admin_api/serializers_membership_plan_rules.py', '_gate',
                                ('membership',) + tuple('feature:membership.' + name for name in PLAN_FIELDS),
                                _plan_gate, modules=('membership',), features=tuple('membership.' + n for n in PLAN_FIELDS)),
    'r16_plan_sac': space_case(APPS + 'admin_api/serializers_membership_plans.py',
                               'MembershipPlanSerializer.validate_sac_code', ('feature:billing.plan_sac',), _plan_sac,
                               features=('billing.plan_sac',)),
    'r16_event_default': space_case(APPS + 'admin_api/serializers_makerspace_mutations.py',
                                    'MakerspaceMutationMixin._validate_event_default',
                                    ('feature:events.organization_audience',), _event_default,
                                    modules=('events',), features=('events.organization_audience',)),
    'r16_issue_expectations': space_case(APPS + 'hardware_requests/kit_checklists.py', 'issue_expectations',
                                         ('feature:loans.kit_checklist',), _issue_expectations,
                                         features=('loans.kit_checklist',)),
    'r16_machines_now': space_case(APPS + 'presence/views_display.py', 'PublicMachinesNowView.get', ('machines',),
                                   _machines_now),
    'r16_subject_makerspace': space_case(APPS + 'data_export/subject_views.py', 'SubjectExportBaseView.makerspace',
                                         ('member_accounts',), _subject_makerspace, modules=('membership',),
                                         features=('membership.self_export',)),
    'r16_subject_create': space_case(APPS + 'data_export/subject_services.py', 'create_subject_export',
                                     ('member_accounts',), _subject_create, modules=('membership',),
                                     features=('membership.self_export',)),
    'r16_timing_update': space_case(APPS + 'integrations/timing_settings.py', 'update_policy', ('notifications',),
                                    _timing_update),
}
