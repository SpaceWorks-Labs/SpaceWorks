"""Round 26, lane f (`r25f`): the two `membership` readers of `apps/admin_api` lane b left blocked.

* `r25f_request_approve`: `AdminRequestApproveView.post` line 198 (`require_module(makerspace, "membership")`, reached only
  with a `plan_id`). The earlier imported guard `require_module_for_request` does NOT read the module for a STAFF invitation
  (an INVITE whose role grants actions), so with that request and a plan the traced line is the one that decides. One
  invitation per phase (an approval changes the request).
* `r25f_plan_archive`: `_set_archived` line 34 is the under-lock re-check behind `_gated_makerspace` (imported, reads
  `membership` first). A shadow pair: on / restored the real service runs and reads line 34; off the imported guard refuses.
"""
from tests.census.r18_support_census_D13 import APPS, actor, gated, space_case
from tests.census.r15_support_census_D13 import expected_answer

ADMIN = APPS + 'admin_api/'


def r25_f_approve_seed(space):
    from apps.makerspaces.models import MakerspaceRole, MembershipPlan, MembershipRequest
    role = MakerspaceRole.objects.get(makerspace=space, slug='space_manager')
    assert role.granted_actions, 'the staff-invitation path needs a role that grants actions'
    space._d13_r26_role = role
    space._d13_r26_plan = MembershipPlan.objects.create(makerspace=space, name='d13 r26 plan', slug='d13-r26-plan',
                                                        interval='monthly', amount=0, currency='inr')
    space._d13_r26_requests = [MembershipRequest.objects.create(
        makerspace=space, invite_email='d13-r26-%d@example.test' % index, kind='invite', state='invited',
        assigned_role=role) for index in range(3)]
    space._d13_r26_calls = 0


def _approve(space, key):
    from django.urls import reverse
    from tests.census.r15_support_census_D13 import _refusal
    item = space._d13_r26_requests[space._d13_r26_calls]
    space._d13_r26_calls += 1
    url = reverse('admin-membership-request-approve', args=[item.pk])
    body = {'role_id': space._d13_r26_role.pk, 'plan_id': space._d13_r26_plan.pk}
    try:
        response = space._d13_settings_client.post(url, body, format='json', HTTP_X_MAKERSPACE_ID=str(space.pk))
    except Exception as exc:  # noqa: BLE001 - the approval service failed AFTER line 198 passed the switch
        expected_answer(exc)
        return 'reached'
    return 'refused' if response.status_code == 404 and _refusal(getattr(response, 'data', None), key) else 'reached'


def r25_f_plan_seed(space):
    from apps.makerspaces.models import MembershipPlan
    space._d13_r26_plan = MembershipPlan.objects.create(makerspace=space, name='d13 r26 plan', slug='d13-r26-plan',
                                                        interval='monthly', amount=0, currency='inr')


def _archive(space, key):
    from apps.admin_api.views_membership_plan_archive import _set_archived
    from apps.makerspaces.models import MembershipPlan
    plan = MembershipPlan.objects.get(pk=space._d13_r26_plan.pk)
    return gated(lambda: _set_archived(actor(), plan, True), key)


SHADOW_PAIRS = (('r25f_plan_archive', 'membership'),)

CASES = {
    'r25f_request_approve': space_case(
        ADMIN + 'views_member_memberships.py', 'AdminRequestApproveView.post', ('membership',), _approve,
        seed=r25_f_approve_seed),
    'r25f_plan_archive': space_case(
        ADMIN + 'views_membership_plan_archive.py', '_set_archived', ('membership',), _archive, seed=r25_f_plan_seed),
}
