"""Round 18 (part c): payload / list readers and the local-staff `policy_space` twin.

Same contract as the other round-18 files: the REAL reader runs on / off / restored and the case reports what the
reader's own contract says differs between the two states (a section of a payload, a row in a list, a queried table).
"""
from tests.census.r18_support_census_D13 import (
    APPS, fresh, ns, queried, request_of, seed_member, space_case, value_case,
)
from tests.census.r18_dual_census_D13 import both, dual_case, seed_member_staff


def _table(module, name):
    import importlib
    return getattr(importlib.import_module(module), name)._meta.db_table


def _bootstrap(space, key):
    from apps.integrations.models_endpoints import ChannelConfiguration
    from apps.makerspaces.platform import bootstrap_payload
    return queried(lambda: bootstrap_payload(fresh(space)), ChannelConfiguration._meta.db_table)


def _policy_space(space, key):
    from apps.integrations.views_timing import policy_space
    return both(space, key, lambda user: policy_space(user, space.pk))


def _broadcast_options(space, key):
    from apps.notifications.views_broadcasts import BroadcastCreateView
    response = BroadcastCreateView().get(request_of(), space.pk)
    return bool(response.data['machine_types'])


def seed_machine_and_nothing(space):
    from tests.census.r15_support_census_D13 import seed_machine
    seed_machine(space)


def _native_push(space, key):
    from apps.integrations.push import deliver_native_push
    log = ns(makerspace_id=space.pk, makerspace=fresh(space), feature='events', event='x', payload={})
    return queried(lambda: deliver_native_push(log), _table('apps.integrations.models_push', 'PlatformPushSettings'))


def _event_space_ids(space, key):
    from apps.makerspaces.account_profile_activity import _event_space_ids as run
    return space.pk in run(space._d13_member.user)


def _request_list(space, key):
    from django.urls import reverse
    from apps.makerspaces.models import MembershipRequest
    from apps.accounts.models import User
    from tests.census.usage_world_census_D13 import person
    applicant = User.objects.filter(username='d13-r18-applicant').first() or person('d13-r18-applicant')
    MembershipRequest.objects.get_or_create(makerspace=space, user=applicant, kind='request',
                                            defaults={'state': 'requested'})
    response = space._d13_settings_client.get(reverse('admin-membership-requests'), {'makerspace_id': space.pk},
                                              HTTP_X_MAKERSPACE_ID=str(space.pk))
    assert response.status_code < 500, response.status_code
    return bool(response.data.get('results'))


def _bootstrap_case(channel):
    return space_case(APPS + 'makerspaces/platform.py', 'bootstrap_payload', (channel,), _bootstrap)


CASES = {
    'r18_bootstrap_sms': _bootstrap_case('sms'),
    'r18_bootstrap_whatsapp': _bootstrap_case('whatsapp'),
    'r18_policy_space': dual_case(APPS + 'integrations/views_timing.py', 'policy_space', ('notifications',),
                                  _policy_space, seed=seed_member_staff),
    'r18_broadcast_options': value_case(APPS + 'notifications/views_broadcasts.py', 'BroadcastCreateView.get',
                                        ('machines',), _broadcast_options, modules=('membership', 'notifications'),
                                        features=('membership.broadcasts',), seed=seed_machine_and_nothing),
    'r18_native_push': space_case(APPS + 'integrations/push.py', 'deliver_native_push', ('feature:mobile.push',),
                                  _native_push, features=('mobile.push',)),
    'r18_event_space_ids': value_case(APPS + 'makerspaces/account_profile_activity.py', '_event_space_ids',
                                      ('events',), _event_space_ids, seed=seed_member),
    'r18_request_list': value_case(APPS + 'admin_api/views_member_memberships.py',
                                   'AdminMembershipRequestListView.get', ('membership',), _request_list),
}
