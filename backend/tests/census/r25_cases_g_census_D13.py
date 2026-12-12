"""Integration lane G (`r25g`): the one reader no earlier lane covered, found by the integration re-derivation.

`integrations.views_push.PushDeviceListCreateView.post` line 57 reads `feature:mobile.push` (`require_feature`) after
`require_native_selected_makerspace`. The existing proof is `tests/integrations/test_mobile_switch_cx11b_p2.py`; this case
runs the SAME routed request through the generic on / off / restored reader cycle so the census drives the real view:
on and restored the device registration is reached (201 then 200), off the view answers the typed 404 `feature_disabled`.
A browser client or an unselected makerspace is refused earlier (different code), so only the typed switch refusal counts.
Registered through `r14_cases_census_D13.lane_modules()` like every other lane; no gap JSON is touched. Django is lazy.
"""
from tests.census.r17_support_census_D13 import D, reached_or_refused

VIEWS = 'apps/integrations/views_push.py'
BODY = {'token': 'd13_r25g_device_token_1234567890', 'provider': 'fcm', 'environment': 'development'}


def seed_native_member(space):
    from tests.notifications.test_object_switches_cx11b_p2 import personal_client
    from tests.payments.account_helpers import make_payer
    person = make_payer('d13-r25g-push-' + str(space.pk), space)
    space._d13_r25g_client = personal_client(person, space, True)


def _register(space, key):
    """'refused' only for the typed 404 `feature_disabled` of the mobile.push switch, else 'reached'."""
    from django.test import override_settings
    with override_settings(PUSH_TOKEN_HMAC_KEY='p' * 64):
        response = space._d13_r25g_client.post('/api/v1/integrations/push/devices', BODY, format='json')
    code = getattr(response, 'data', None) and response.data.get('code')
    if response.status_code == 404 and code == 'feature_disabled':
        return 'refused'
    assert response.status_code in (200, 201), (response.status_code, getattr(response, 'data', None))
    return 'reached'


CASES = {
    'r25g_push_register': D((VIEWS, 'PushDeviceListCreateView.post'), ('feature:mobile.push',), _register, reached_or_refused,
                            modules=('mobile', 'member_accounts', 'membership', 'notifications'), features=('mobile.push',),
                            seed=seed_native_member),
}
