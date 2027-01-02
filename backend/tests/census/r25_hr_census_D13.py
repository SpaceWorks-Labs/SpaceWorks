"""Round 21 (lane A, `r25`): hardware_requests readers.

Same contract as rounds 15-20: the REAL reader runs for a `world` tenant on / off / restored (`reader_cycle`), or, where an
earlier unconditional guard of the same reader answers first while the key is off, through `shadow_cycle` (pairs listed in
`r25_cases_a_census_D13.SHADOW_PAIRS`). Where the switch picks a branch, the observation patches the callee of each branch
at the reader's own imported name and reports which one ran. Django is imported lazily.
"""
from tests.census.r18_support_census_D13 import APPS, actor, fresh, gated, http_gated, ns, space_case, value_case
from tests.census.r15_support_census_D13 import expected_answer
from tests.census.r15_support_census_D13 import CaseStop

HR = APPS + 'hardware_requests/'


def _person(space, name):
    """One account per (tenant, name): the cycle calls a reader three times on the same tenant."""
    from tests.census.usage_world_census_D13 import person
    cache = space.__dict__.setdefault('_d13_r25_people', {})
    if name not in cache:
        cache[name] = person(name + '-' + str(space.pk))
    return cache[name]


def _member(space, name='d13-r25-member'):
    from apps.makerspaces.models import MakerspaceMembership
    from tests.accounts.account_factories import make_membership
    user = _person(space, name)
    if not MakerspaceMembership.objects.filter(user=user, makerspace=space).exists():
        make_membership(user, space)
    return user


def seed_kit(space):
    from uuid import uuid4
    from tests.return_helpers import make_product
    space._d13_product = make_product(space, 'D13 r25 kit', kit_components=[{'key': str(uuid4()), 'label': 'Strap', 'quantity': 2}])


def _kit_preview(space, key):
    from apps.hardware_requests.kit_preview import preview_targets
    items = [{'product_id': space._d13_product.pk, 'quantity': 1}]
    return bool(preview_targets(actor(), fresh(space), items=items))


def _charge(space, key):
    """'refused' only for the typed `PricingDisabled`; any later answer means the pricing switch was passed."""
    from django.db import transaction
    from apps.hardware_requests.loan_charges_damage import charge_accountability
    from apps.payments.pricing.errors import PricingDisabled
    from apps.hardware_requests.models import RequesterAccountability
    from tests.return_helpers import make_issued_request, make_product
    request = make_issued_request(space, actor(), [(make_product(space, 'D13 r25 charge'), 1)])
    row = RequesterAccountability(pk=0, makerspace=space, request=request,
                                  issue_type=RequesterAccountability.IssueType.DAMAGED)
    try:
        with transaction.atomic():
            charge_accountability(row, actor(), amount=1)
    except PricingDisabled:
        return 'refused'
    except Exception as exc:  # noqa: BLE001 - raised after the pricing switch was read
        expected_answer(exc)
        return 'reached'
    return 'reached'


def _authorized_loans(space, key):
    from apps.hardware_requests.loan_context_access import authorized_request_queryset
    return gated(lambda: authorized_request_queryset(actor(), fresh(space)), key)


def seed_waitlist_entry(space):
    from apps.hardware_requests.models_loans import LoanWaitlistEntry
    from tests.return_helpers import make_product
    user = _member(space)
    space._d13_member = user
    space._d13_entry = LoanWaitlistEntry.objects.create(makerspace=space, product=make_product(space, 'D13 r25 wait'), user=user, quantity=1)


def _waitlist_leave(space, key):
    from apps.hardware_requests.loan_depth_views import MemberWaitlistLeaveView
    return gated(lambda: MemberWaitlistLeaveView().post(ns(user=space._d13_member), space.pk, space._d13_entry.pk), key)


def _contact_code(space, key):
    from django.urls import reverse
    from rest_framework.test import APIClient
    from tests.census.inventory_census_D07 import answer

    response = APIClient().post(reverse('hardware_requests:request-contact-code', args=(space.slug,)), {
        'email': 'd13-contact@example.test', 'website': 'honeypot',
    }, format='json')
    result = answer(response)
    assert result in {(202, None), (404, 'feature_disabled')}, response.data
    if result == (404, 'feature_disabled'):
        assert response.data['feature'] == 'loans.enabled'
        return 'refused'
    return 'reached'


def _submit_branch(space, key):
    """Which borrower check the request view chose: 'admit' (membership on) or 'account' (membership off)."""
    from unittest import mock
    from apps.hardware_requests import public_request_views as views
    seen = []
    with mock.patch.object(views, 'admit_borrower', side_effect=lambda *a, **k: seen.append('admit')), \
            mock.patch.object(views, 'require_active_account', side_effect=lambda *a, **k: seen.append('account')):
        from django.urls import reverse
        response = space._d13_settings_client.post(reverse('hardware_requests:request-submit', args=(space.slug,)), {},
                                                   format='json', HTTP_X_MAKERSPACE_ID=str(space.pk))
    assert response.status_code < 500, response.status_code
    return seen[0] if seen else 'none'


def _submit_locked(space, key):
    from unittest import mock
    from django.db import transaction
    from apps.hardware_requests.request_submission_locked import submit_locked
    borrower = _person(space, 'd13-r25-locked')

    def run():
        with transaction.atomic(), mock.patch('apps.hardware_requests.pickup_windows.validate_window',
                                              side_effect=CaseStop('stop before the request row')):
            submit_locked(fresh(space), [], '', requester_principal=borrower, contact_snapshot=None, audit_actor=borrower,
                          account_less_marker=None, contact_key=None, pickup_from=None, pickup_until=None, waitlist_entry_id=None)
    return gated(run, key)


def _contact_mode(space, key):
    from apps.hardware_requests.self_checkout_contact import contact_mode
    try:
        return ('ok', contact_mode(ns(user=None), fresh(space), taking=True))
    except Exception as exc:  # noqa: BLE001 - the refusal type is what the switch decides
        return ('raised', type(exc).__name__)


def _checkout_tool(space, key):
    """`checkout_tool` with the storage-bound evidence steps stubbed at the module's own names: the switch lines still run."""
    from unittest import mock
    from apps.hardware_requests import self_checkout_issue as issue
    with mock.patch.object(issue, '_public_evidence', return_value=ns(pk=0)), \
            mock.patch.object(issue, 'validate_evidence_upload', return_value=object()):
        return gated(lambda: issue.checkout_tool(fresh(space), _member(space), 'x', evidence_id=1), key)


def _container_branch(space, key):
    """The container id the direct handout passed on: the id when containers are installed, None when off."""
    from unittest import mock
    from apps.hardware_requests import direct_loan_views as views
    seen = []

    class Fake:
        def __init__(self, data=None, **kw):
            self.validated_data = {'container_id': 7, 'borrower_id': 1, 'evidence_id': 1, 'kit_checklist': []}

        def is_valid(self, **kw):
            return True
    with mock.patch.object(views, 'DirectLoanIssueSerializer', Fake), mock.patch.object(views, 'DirectLoanSerializer'), \
            mock.patch.object(views, '_borrower_for_makerspace'), \
            mock.patch.object(views.direct_loan_workflow, 'issue_direct_loan', side_effect=lambda *a, **k: seen.append(k['container_id'])):
        views.DirectLoanListCreateView().post(ns(user=actor(), data={}, headers={}), space.pk)
    return seen[0]


def _kiosk_container(space, key):
    from unittest import mock
    from apps.hardware_requests import kiosk_online_commands as kiosk
    seen = []
    data = {'container_id': 7, 'borrower_id': 1, 'evidence_id': 1}
    with mock.patch.object(kiosk, 'DirectLoanSerializer'), mock.patch('apps.hardware_requests.direct_loan_views._borrower_for_makerspace'), \
            mock.patch.object(kiosk.direct_loan_workflow, 'issue_direct_loan', side_effect=lambda *a, **k: seen.append(k['container_id']) or mock.MagicMock()):
        kiosk._direct_handout(fresh(space), actor(), data)
    return seen[0]


def _on_is_seven(key, on):
    return 7 if on else None


CASES = {
    'r25a_kit_preview': value_case(HR + 'kit_preview.py', 'preview_targets', ('feature:loans.kit_checklist',), _kit_preview,
                                   features=('loans.kit_checklist',), seed=seed_kit),
    'r25a_charge': space_case(HR + 'loan_charges_damage.py', 'charge_accountability', ('feature:charges.pricing',), _charge,
                              features=('charges.pricing',)),
    'r25a_authorized_loans': space_case(HR + 'loan_context_access.py', 'authorized_request_queryset', ('feature:loans.enabled',),
                                        _authorized_loans, features=('loans.enabled',), modules=('request_workflow',)),
    'r25a_waitlist_leave': space_case(HR + 'loan_depth_views.py', 'MemberWaitlistLeaveView.post', ('feature:loans.enabled',),
                                      _waitlist_leave, features=('loans.enabled',), modules=('request_workflow',),
                                      seed=seed_waitlist_entry),
    'r25a_contact_code': space_case(HR + 'public_contact_views.py', 'RequestContactCodeView.post', ('feature:loans.enabled',),
                                    _contact_code, features=('loans.enabled',), modules=('request_workflow',)),
    'r25a_submit_membership': value_case(HR + 'public_request_views.py', 'RequestSubmitView.post', ('membership',), _submit_branch,
                                         lambda key, on: 'admit' if on else 'account', modules=('membership', 'request_workflow')),
    'r25a_submit_locked': space_case(HR + 'request_submission_locked.py', 'submit_locked', ('feature:loans.enabled',),
                                     _submit_locked, features=('loans.enabled',), modules=('request_workflow',)),
    'r25a_contact_mode': value_case(HR + 'self_checkout_contact.py', 'contact_mode', ('feature:inventory.contact_self_checkout',),
                                    _contact_mode, lambda key, on: ('ok', True) if on else ('raised', 'PermissionDenied'),
                                    features=('inventory.contact_self_checkout',)),
    'r25a_checkout_tool': space_case(HR + 'self_checkout_issue.py', 'checkout_tool', ('feature:inventory.self_checkout',),
                                     _checkout_tool, features=('inventory.self_checkout',)),
    'r25a_direct_containers': value_case(HR + 'direct_loan_views.py', 'DirectLoanListCreateView.post', ('containers',),
                                         _container_branch, _on_is_seven, modules=('containers',),
                                         features=('inventory.self_checkout',)),
    'r25a_kiosk_containers': value_case(HR + 'kiosk_online_commands.py', '_direct_handout', ('containers',), _kiosk_container,
                                        _on_is_seven, modules=('containers',)),
}
