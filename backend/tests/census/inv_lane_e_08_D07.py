"""D07 inventory lane E, reviewed answer pairs of a foreign PUBLIC makerspace (CEN-AE; decision 1081(2)). Importing this never touches the DB.

Each route's lookup (`get_object_or_404(servable_queryset(), pk=...)` / `get_public_makerspace`) finds a real PUBLIC foreign space and
answers from the caller's own rows there (an empty feed, a 404 about the child, a 403 about membership); a missing space answers 404.
A public space's existence is not secret. The probe (`test_inv_lane_e_03_D07`) ALSO proves that the same foreign space made NON-PUBLIC
(suspended) answers exactly like the missing one (`inv_lane_e_08_D07.hidden_check`).
{(operation key, selector, transport): ((foreign), (missing), "file:line of the lookup")}
"""
REVIEWED_PAIRS = {
    (('hardware_requests:member-borrowing-history', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/borrowing-history'), 'makerspace_id', 'browser'): ((200, None), (404, 'not_found'), 'apps/hardware_requests/member_history_views.py:34'),
    (('hardware_requests:member-loan-waitlist', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/waitlist'), 'makerspace_id', 'browser'): ((200, None), (404, 'not_found'), 'apps/hardware_requests/loan_depth_views.py:138'),
    (('hardware_requests:member-loan-waitlist-leave', 'POST', '/api/v1/member/makerspaces/<int:makerspace_id>/waitlist/<int:pk>/leave'), 'makerspace_id', 'browser'): ((404, 'not_found'), (404, 'not_found'), 'apps/hardware_requests/loan_depth_views.py:166'),
    (('hardware_requests:member-request-withdraw', 'POST', '/api/v1/member/makerspaces/<int:makerspace_id>/requests/<int:pk>/withdraw'), 'makerspace_id', 'browser'): ((404, 'not_found'), (404, 'not_found'), 'apps/hardware_requests/loan_depth_views.py:106'),
    (('member-admission', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/admission'), 'makerspace_id', 'browser'): ((200, None), (404, 'not_found'), 'apps/makerspaces/views_admission.py:80'),
    (('member-admission-cancel', 'POST', '/api/v1/member/makerspaces/<int:makerspace_id>/admission/<int:request_id>/cancel'), 'makerspace_id', 'browser'): ((404, 'not_found'), (404, 'not_found'), 'apps/makerspaces/views_admission.py:108'),
    (('member-day-pass-purchase', 'POST', '/api/v1/member/makerspaces/<int:makerspace_id>/day-passes/<int:product_id>/purchase'), 'makerspace_id', 'browser'): ((404, 'not_found'), (404, 'not_found'), 'apps/makerspaces/views_guest_passes.py:181'),
    (('member-day-passes', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/day-passes'), 'makerspace_id', 'browser'): ((200, None), (404, 'not_found'), 'apps/makerspaces/views_guest_passes.py:165'),
    (('member-guardian-consent-revoke', 'POST', '/api/v1/member/makerspaces/<int:makerspace_id>/guardian-consents/<int:profile_id>/revoke'), 'makerspace_id', 'browser'): ((404, 'not_found'), (404, 'not_found'), 'apps/admin_api/views_community_minors.py:198'),
    (('member-guardian-consent-sign', 'POST', '/api/v1/member/makerspaces/<int:makerspace_id>/guardian-consents/<int:profile_id>/sign'), 'makerspace_id', 'browser'): ((404, 'not_found'), (404, 'not_found'), 'apps/makerspaces/views_community_member.py:77'),
    (('member-guardian-consents', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/guardian-consents'), 'makerspace_id', 'browser'): ((200, None), (404, 'not_found'), 'apps/makerspaces/views_community_member.py:51'),
    (('member-guest-pass-waiver', 'POST', '/api/v1/member/makerspaces/<int:makerspace_id>/guest-passes/<int:pass_id>/accept-waiver'), 'makerspace_id', 'browser'): ((404, 'not_found'), (404, 'not_found'), 'apps/makerspaces/views_guest_passes.py:78'),
    (('member-guest-passes', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/guest-passes'), 'makerspace_id', 'browser'): ((200, None), (404, 'not_found'), 'apps/makerspaces/views_guest_passes.py:63'),
    (('member-my-usage', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/my-usage'), 'makerspace_id', 'browser'): ((403, 'permission_denied'), (404, 'not_found'), 'apps/makerspaces/member_usage_views.py:47'),
    (('member-own-guardian-consent', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/my-guardian-consent'), 'makerspace_id', 'browser'): ((200, None), (404, 'not_found'), 'apps/makerspaces/views_community_minor_status.py:61'),
    (('member-referrals', 'POST', '/api/v1/member/makerspaces/<int:makerspace_id>/referrals'), 'makerspace_id', 'browser'): ((403, 'permission_denied'), (404, 'not_found'), 'apps/makerspaces/views_member_referrals.py:31'),
    (('member-sponsored-guest-revoke', 'POST', '/api/v1/member/makerspaces/<int:makerspace_id>/guest-passes/sponsored/<int:pass_id>/revoke'), 'makerspace_id', 'browser'): ((404, 'not_found'), (404, 'not_found'), 'apps/makerspaces/views_guest_passes.py:150'),
    (('member-sponsored-guests', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/guest-passes/sponsored'), 'makerspace_id', 'browser'): ((200, None), (404, 'not_found'), 'apps/makerspaces/views_guest_passes.py:94'),
    (('member-volunteer-credits', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/volunteer-credits'), 'makerspace_id', 'browser'): ((200, None), (404, 'not_found'), 'apps/makerspaces/views_community_member.py:135'),
    (('member-volunteer-hours', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/volunteer-hours'), 'makerspace_id', 'browser'): ((200, None), (404, 'not_found'), 'apps/makerspaces/views_community_member.py:111'),
    (('member-volunteer-hours', 'POST', '/api/v1/member/makerspaces/<int:makerspace_id>/volunteer-hours'), 'makerspace_id', 'browser'): ((403, 'membership_required'), (404, 'not_found'), 'apps/makerspaces/views_community_member.py:111'),
    (('member-waiver', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/waiver'), 'makerspace_id', 'browser'): ((404, 'not_found'), (404, 'not_found'), 'apps/makerspaces/views_memberships.py:144'),
    (('member-admission-file', 'DELETE', '/api/v1/member/makerspaces/<int:makerspace_id>/admission/files/<int:asset_id>'), 'makerspace_id', 'browser'): ((404, 'not_found'), (404, 'not_found'), 'apps/makerspaces/views_admission.py:34 (own_admission_space: a servable space is found, the caller owns no such file there)'),
    (('member-admission-file-link', 'GET', '/api/v1/member/makerspaces/<int:makerspace_id>/admission/files/<int:asset_id>/link'), 'makerspace_id', 'browser'): ((404, 'not_found'), (404, 'not_found'), 'apps/makerspaces/views_admission.py:34'),
    (('member-sponsored-guests', 'POST', '/api/v1/member/makerspaces/<int:makerspace_id>/guest-passes/sponsored'), 'makerspace_id', 'browser'): ((403, 'sponsor_not_member'), (404, 'not_found'), 'apps/makerspaces/views_guest_passes.py:94'),
    (('public-day-passes', 'GET', '/api/v1/public/<slug:makerspace_slug>/day-passes'), 'makerspace_slug', 'browser'): ((200, None), (404, 'not_found'), 'apps/makerspaces/views_guest_passes.py:204'),
    (('public-day-passes', 'GET', '/api/v1/public/<slug:makerspace_slug>/day-passes'), 'makerspace_slug', 'native'): ((200, None), (404, 'not_found'), 'apps/makerspaces/views_guest_passes.py:204'),
    (('public-membership-admission', 'GET', '/api/v1/public/<slug:makerspace_slug>/membership-admission'), 'makerspace_slug', 'browser'): ((200, None), (404, 'not_found'), 'apps/makerspaces/views_admission.py:70'),
}

PUBLIC_SLUGS = ("makerspace_slug",)


class HiddenSpaceDisclosure(AssertionError):
    """PRODUCT DEFECT (strict xfail): the source-gate middleware locks the pk-addressed makerspace of a state-changing request BEFORE the
    view resolves it, so a suspended (non-public) space answers 423 while a missing one answers 404 (apps/tenant_migration/middleware.py:148
    via `boundary_tenant_write`). A hidden space must conceal with an identical 404 (decision 1081(2))."""


# POST routes addressed by the numeric `makerspace_id` (the middleware resolves the lock target from the path).
HIDDEN_DISCLOSURE = frozenset({
    "member-loan-waitlist-leave", "member-request-withdraw", "member-admission-cancel", "member-day-pass-purchase",
    "member-guardian-consent-revoke", "member-guardian-consent-sign", "member-guest-pass-waiver", "member-referrals",
    "member-sponsored-guest-revoke", "member-volunteer-hours", "member-sponsored-guests", "member-admission-file",
})


def disclosure(op):
    """State-changing requests only: the source-gate lock is taken for non-GET methods (apps/tenant_migration/middleware.py:36-38)."""
    return op.method not in {"GET", "HEAD", "OPTIONS"} and op.bare_name in HIDDEN_DISCLOSURE


def _body(response):
    """The body of a DRF `Response` or of a middleware `JsonResponse` (which has no `.data`)."""
    import json
    data = getattr(response, "data", None)
    return data if data is not None else json.loads(response.content or b"null")


def hidden_check(op, selector, transport, home, away, client):
    """The foreign space made NON-PUBLIC (suspended, as `inv_lane_a_05` does) must answer EXACTLY like a missing one: a hidden space conceals."""
    from apps.makerspaces.models import Makerspace
    from tests.census.adapters.d07_factory import prepare
    from tests.census.guard_census_D07 import no_domain_writes
    from tests.census.inv_probe_D07 import refusal_pair
    from tests.census.inventory_census_D07 import MISSING, send
    prepared = prepare(op, home, transport=transport)
    foreign, missing = (away.space.slug, "d07-missing") if selector in PUBLIC_SLUGS else (away.space.pk, MISSING)
    Makerspace.objects.filter(pk=away.space.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)

    def ask(value):
        with no_domain_writes(route_name=op.bare_name):
            return send(client, op, body=prepared.body, query=prepared.query, bindings={**prepared.bindings, selector: value})

    hidden, gone = ask(foreign), ask(missing)
    from tests.census.inventory_census_D07 import answer
    if disclosure(op) and (answer(hidden) != answer(gone) or _body(hidden) != _body(gone)):
        raise HiddenSpaceDisclosure((op.key, transport, answer(hidden), answer(gone), "a suspended space is not concealed like a missing one"))
    from tests.census.inventory_census_D07 import answer
    assert answer(hidden) == answer(gone) and _body(hidden) == _body(gone), (op.key, transport, answer(hidden), _body(hidden), answer(gone), _body(gone))
