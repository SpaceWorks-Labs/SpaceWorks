"""Round 21 (lane A, `r25`): the contextual equipment-request intake (`create_pending`, `_preflight_equipment`, the self view).

`create_pending` is called with the key-provisioning step and the source bridge stubbed at the service's own imported names
(`_preflight_equipment` stops the call with a sentinel; `bridge.preauthorize_*` and the two borrower checks record which one
ran), so the real switch lines run on a real tenant and the observation is the branch the switch chose. Django is imported
lazily.
"""
from tests.census.r18_support_census_D13 import actor, fresh, gated, space_case, value_case
from tests.census.r25_hr_census_D13 import HR, _person


class _Stop(Exception):
    """Raised by the stubbed preflight: the intake got past every borrower and switch check."""


def _kwargs(space, kind, borrower):
    from uuid import uuid4
    return dict(makerspace_id=space.pk, actor=actor(), borrower=borrower, intent_kind=kind, operation_id=uuid4(),
                event_registration_id=1 if kind == 'staff' else None, booking_id=None, booking_token=None, borrower_id=None,
                items=[], kit=None, requested_for='', pickup_from=None, pickup_until=None, waitlist_entry_id=None,
                canonical_fields={})


def _intake(space, kind):
    """-> ('stopped' | SurfaceOff key | exception name, [borrower checks that ran])."""
    from unittest import mock
    from apps.hardware_requests import contextual_equipment_service as service
    from apps.makerspaces.guards import SurfaceOff
    ran = []
    with mock.patch.object(service, '_preflight_equipment', side_effect=_Stop), \
            mock.patch.object(service, 'admit_borrower', side_effect=lambda *a, **k: ran.append('admit')), \
            mock.patch.object(service, 'require_active_account', side_effect=lambda *a, **k: ran.append('account')), \
            mock.patch.object(service.bridge, 'preauthorize_self'), \
            mock.patch.object(service.bridge, 'preauthorize_staff', return_value=actor()):
        try:
            service.create_pending(**_kwargs(fresh(space), kind, actor() if kind == 'self' else None))
        except _Stop:
            return 'stopped', ran
        except SurfaceOff as exc:
            return 'refused:' + exc.key, ran
    return 'returned', ran


def _inventory_gate(space, key):
    outcome, _ = _intake(space, 'self')
    return 'refused' if outcome.startswith('refused:public_inventory') else 'reached'


def _membership_branch(space, key):
    return tuple(_intake(space, kind)[1][0] for kind in ('self', 'staff'))


def _self_view(space, request_data):
    from rest_framework.test import APIRequestFactory, force_authenticate
    from apps.hardware_requests import contextual_equipment_views as views
    request = APIRequestFactory().post('/api/v1/public/%s/requests/contextual' % space.slug, request_data, format='json')
    force_authenticate(request, user=_person(space, 'd13-r25-view'))
    return views.ContextualSelfView.as_view()(request, makerspace_slug=space.slug)


def _view_inventory(space, key):
    return _self_view(fresh(space), {'website': 'spam'}).status_code


def _view_membership(space, key):
    from unittest import mock
    from apps.hardware_requests import contextual_equipment_views as views
    ran = []
    with mock.patch.object(views, 'admit_borrower', side_effect=lambda *a, **k: ran.append('admit')), \
            mock.patch.object(views, 'require_active_account', side_effect=lambda *a, **k: ran.append('account')):
        assert _self_view(fresh(space), {'website': 'spam'}).status_code == 201
    return ran[0]


def seed_kit_world(space):
    """A public returnable product, plus a published kit version holding it (both preflight branches)."""
    from apps.inventory.models import EquipmentKitTemplate, EquipmentKitVersion
    from tests.return_helpers import make_product
    product = make_product(space, 'D13 r25 returnable', is_public=True, is_consumable=False)
    line = {'product_id': product.pk, 'quantity_per_person': 1, 'kind': 'returnable'}
    template = EquipmentKitTemplate.objects.create(makerspace=space, name='d13 r25 kit', published_for_contexts=True)
    EquipmentKitVersion.objects.create(template=template, version=1, name='d13 r25 kit', lines=[line])
    space._d13_preflight = (product.pk, template.pk)


def _preflight(space, key):
    """Both branches of the preflight (loose items, then the kit); each ends in its `loans.enabled` read."""
    from apps.hardware_requests.contextual_equipment_service import _preflight_equipment
    product_id, template_id = space._d13_preflight
    return tuple(gated(lambda call=call: call(), key) for call in (
        lambda: _preflight_equipment(fresh(space), [{'product_id': product_id, 'quantity': 1}], None),
        lambda: _preflight_equipment(fresh(space), [], {'id': template_id, 'version': 1})))


SHADOW_PAIRS = (('r25a_preflight_loans', 'feature:loans.enabled'),)

CASES = {
    'r25a_create_inventory': space_case(HR + 'contextual_equipment_service.py', 'create_pending', ('public_inventory',),
                                        _inventory_gate),
    'r25a_create_membership': value_case(HR + 'contextual_equipment_service.py', 'create_pending', ('membership',),
                                         _membership_branch, lambda key, on: ('admit', 'admit') if on else ('account', 'account'),
                                         modules=('membership', 'public_inventory')),
    'r25a_view_inventory': value_case(HR + 'contextual_equipment_views.py', 'ContextualSelfView.post', ('public_inventory',),
                                      _view_inventory, lambda key, on: 201 if on else 404),
    'r25a_view_membership': value_case(HR + 'contextual_equipment_views.py', 'ContextualSelfView.post', ('membership',),
                                       _view_membership, lambda key, on: 'admit' if on else 'account',
                                       modules=('membership', 'public_inventory')),
    'r25a_preflight_loans': value_case(HR + 'contextual_equipment_service.py', '_preflight_equipment',
                                       ('feature:loans.enabled',), _preflight,
                                       lambda key, on: ('reached', 'reached') if on else ('refused', 'refused'),
                                       features=('loans.enabled',), modules=('request_workflow', 'public_inventory'),
                                       seed=seed_kit_world),
}
