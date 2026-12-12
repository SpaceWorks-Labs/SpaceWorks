"""Round 17 (part b2): loan, kit, consumable-use and pack-space readers."""
from tests.census.r17_support_census_D13 import (
    APPS, actor, feat, fresh, gated, ns, request_of, space_case, value_case,
)
from tests.census.r17_services_census_D13 import seed_inventory_manager


def _use_kwargs(space):
    return dict(makerspace_id=space.pk, actor=actor(), product_id=0, operation_id='d13-r17', source_kind='plan',
                source_id=0, quantity=1, note='')


def _linked_use(space, key):
    from apps.inventory.equipment_use_service import linked_use
    return gated(lambda: linked_use(**_use_kwargs(space)), key)


def _linked_use_locked(space, key):
    from django.db import transaction
    from apps.inventory.equipment_use_service import _linked_use

    def run():
        with transaction.atomic():
            _linked_use(**_use_kwargs(space))
    return gated(run, key)


def _create_template(space, key):
    from django.db import transaction
    from apps.inventory.equipment_kit_services import create_template

    def run():
        with transaction.atomic():
            create_template(actor=actor(), makerspace_id=space.pk, name='d13-r17', lines=[])
    return gated(run, key)


def _locked_template(space, key):
    from django.db import transaction
    from apps.inventory.equipment_kit_services import _locked_template

    def run():
        with transaction.atomic():
            _locked_template(actor(), space.pk, 0, 1)
    return gated(run, key)


def _authorized_sql(marker):
    def call(space, key):
        from django.core.exceptions import EmptyResultSet
        from apps.hardware_requests.loan_context_access import authorized_request_queryset
        rows = authorized_request_queryset(actor(), fresh(space))
        try:
            return marker in str(rows.query)
        except EmptyResultSet:
            return False
    return call


def _request_actor(space, key):
    from apps.hardware_requests.loan_context_access import require_request_actor
    loan = ns(makerspace=fresh(space), pk=0, makerspace_id=space.pk)
    return gated(lambda: require_request_actor(actor(), loan), key)


def _pack_space(space, key):
    from apps.makerspaces.space_pack_services import authorized_space
    return gated(lambda: authorized_space(space._d13_staff, space.pk, feature=feat(key)), key)


def _closed_notice_space(space, key):
    from apps.makerspaces.closed_notice import PublicClosedNoticeView
    return gated(lambda: PublicClosedNoticeView().space(ns(user=space._d13_staff), space.pk), key)


def _closed_notice_get(space, key):
    from apps.makerspaces.closed_notice import PublicClosedNoticeView
    return gated(lambda: PublicClosedNoticeView().get(request_of(), space.pk), key)


CLOSED = 'feature:public_site.closed_notice'
CASES = {
    'r17_linked_use': space_case(APPS + 'inventory/equipment_use_service.py', 'linked_use',
                                 ('staff_admin', 'feature:inventory.consumables'), _linked_use),
    'r17_linked_use_locked': space_case(APPS + 'inventory/equipment_use_service.py', '_linked_use',
                                        ('staff_admin', 'feature:inventory.consumables'), _linked_use_locked),
    'r17_create_template': space_case(APPS + 'inventory/equipment_kit_services.py', 'create_template',
                                      ('staff_admin',), _create_template),
    'r17_locked_template': space_case(APPS + 'inventory/equipment_kit_services.py', '_locked_template',
                                      ('staff_admin',), _locked_template),
    'r17_authorized_loans': value_case(APPS + 'hardware_requests/loan_context_access.py',
                                       'authorized_request_queryset', ('feature:loans.enabled',),
                                       _authorized_sql('IS NULL')),
    'r17_authorized_checkout': value_case(APPS + 'hardware_requests/loan_context_access.py',
                                          'authorized_request_queryset', ('feature:inventory.self_checkout',),
                                          _authorized_sql('admin_direct')),
    'r17_request_actor': space_case(APPS + 'hardware_requests/loan_context_access.py', 'require_request_actor',
                                    ('feature:loans.enabled',), _request_actor),
    'r17_pack_space': space_case(APPS + 'makerspaces/space_pack_services.py', 'authorized_space',
                                 ('feature:packs.import',), _pack_space, seed=seed_inventory_manager),
    'r17_closed_notice_space': space_case(APPS + 'makerspaces/closed_notice.py', 'PublicClosedNoticeView.space',
                                          (CLOSED,), _closed_notice_space, features=('public_site.closed_notice',),
                                          seed=seed_inventory_manager),
    'r17_closed_notice_get': space_case(APPS + 'makerspaces/closed_notice.py', 'PublicClosedNoticeView.get', (CLOSED,),
                                        _closed_notice_get, features=('public_site.closed_notice',)),
}
