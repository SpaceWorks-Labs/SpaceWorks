"""Round 17: full valid mutations for the shadow family whose locked re-check line only runs when the whole call is valid.

Round 16 dropped the two plan mutations because the valid call did not reach the locked `require_module_locked` line and
the response was not captured. `_valid` now asserts the status of every answer that is not the typed switch refusal, so a
still-invalid body turns the case red WITH its status and body instead of silently counting as 'reached'.
"""
from tests.census.r15_support_census_D13 import _refusal, space_case

ADMIN = 'apps/admin_api/'


def _valid(space, key, method, route, args, data, ok):
    from django.urls import reverse
    client = space._d13_settings_client
    response = getattr(client, method)(reverse(route, args=args), data, format='json', HTTP_X_MAKERSPACE_ID=str(space.pk))
    if response.status_code == 404 and _refusal(getattr(response, 'data', None), key):
        return 'refused'
    assert response.status_code in ok, (route, response.status_code, getattr(response, 'data', None))
    return 'reached'


def _plan(space):
    from apps.makerspaces.models import MembershipPlan
    return MembershipPlan.objects.get(makerspace=space)


def seed_plan(space):
    from apps.makerspaces.models import MembershipPlan
    MembershipPlan.objects.create(makerspace=space, name='d13 r21 plan', slug='d13-r21-plan', interval='monthly', amount=0,
                                  currency='inr')


def _plan_create(space, key):
    from apps.makerspaces.models import MembershipPlan
    body = {'name': 'd13 r21 created %d' % MembershipPlan.objects.filter(makerspace=space).count(), 'interval': 'monthly',
            'amount': '0.000', 'currency': 'inr'}
    return _valid(space, key, 'post', 'admin-membership-plans', (space.pk,), body, (201,))


def _plan_patch(space, key):
    plan = _plan(space)
    return _valid(space, key, 'patch', 'admin-membership-plan-detail', (plan.pk,),
                  {'name': 'd13 r21 renamed %d' % plan.pk}, (200,))


def _machine_create(space, key):
    from apps.machines.models import Machine, MachineType
    kind = MachineType.objects.get(makerspace=space)
    body = {'name': 'd13 r21 machine %d' % Machine.objects.filter(makerspace=space).count(), 'machine_type_id': kind.pk}
    return _valid(space, key, 'post', 'admin-machines', (space.pk,), body, (201,))


def seed_machine_type(space):
    from apps.machines.models import MachineType
    MachineType.objects.create(makerspace=space, name='d13-r21', slug='d13-r21')


def seed_personal_data(space):
    from apps.accounts import pii_access
    from tests.census.r15_support_census_D13 import actor
    pii_access.open_grant(actor(), space, 'D13 destination proof')  # a destination is sent personal data


def _destination(space, key):
    """One valid chat destination for channel `key`: telegram carries a chat id, the others an incoming-webhook URL."""
    from apps.integrations.models_destinations import NotificationDestination
    body = {'channel': key, 'label': 'd13 r21 %s %d' % (key, NotificationDestination.objects.filter(makerspace=space).count())}
    body.update({'telegram_chat_id': '-100123456789'} if key == 'telegram' else {'webhook_url': 'https://8.8.8.8/hooks'})
    from unittest.mock import patch
    # The census blocks real DNS; the SSRF/DNS check is the serializer's own boundary, stubbed at its imported name.
    with patch('apps.admin_api.serializers_notification_destinations.validate_webhook_url', side_effect=lambda value: value):
        return _valid(space, key, 'post', 'admin-notification-destinations', (space.pk,), body, (201,))


CASES = {
    'r21_destination_create': space_case(ADMIN + 'views_notification_destinations.py', 'NotificationDestinationListView.post',
                                         ('telegram', 'slack', 'mattermost', 'discord', 'webhook'), _destination,
                                         seed=seed_personal_data),
    'r21_plan_create': space_case(ADMIN + 'views_membership_plans.py', 'MembershipPlanListCreateView.post',
                                  ('membership',), _plan_create, modules=('membership',)),
    'r21_plan_patch': space_case(ADMIN + 'views_membership_plans.py', 'MembershipPlanDetailView.patch',
                                 ('membership',), _plan_patch, modules=('membership',), seed=seed_plan),
    'r21_machine_create': space_case(ADMIN + 'views_machines.py', 'MachineListCreateView.post', ('machines',),
                                     _machine_create, modules=('machines',), seed=seed_machine_type),
}
