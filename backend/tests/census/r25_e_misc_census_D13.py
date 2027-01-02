"""Round 25 (lane e, `r25e`): groupings, self-service, venue, supervised sessions, subject export, cards, labels, low stock.

Each reader runs for real for a `world` census tenant on / off / restored; the observation is what the switch changes (a typed
refusal, a plain 404, a branch taken, a statement that only runs once the switch passed). `SHADOW_PAIRS` lists the (case, key)
pairs whose earlier guard of the same reader answers first while the key is off (`shadow_census_D13`). Django is imported lazily.
"""
from tests.census.r15_support_census_D13 import seed_machine
from tests.census.r22_support_census_D13 import MEMBERSHIP, seed_scoped_staff
from tests.census.r25_c_accounts_census_D13 import _profile_patch, _session_delete, _venue
from tests.census.r25_c_support_census_D13 import (
    APPS, D, actor, fresh, gated, made_staff_member, member_row, ns, queried, seed_member, space_case, value_case,
)
from tests.census.r15_support_census_D13 import CaseStop, expected_answer


GROUPINGS = ('membership.groupings', 'membership.grouping_scoped_staff')


def _heal(space):
    """Restoring `membership.groupings` does not restore its dependent `grouping_scoped_staff` (pruned with it): give it back."""
    from apps.makerspaces.models import Makerspace
    row = Makerspace.objects.get(pk=space.pk)
    features = set(row.enabled_features or [])
    if {'membership.groupings'} <= features and 'membership.grouping_scoped_staff' not in features \
            and 'membership' in row.enabled_modules:
        Makerspace.objects.filter(pk=row.pk).update(enabled_features=sorted(features | {'membership.grouping_scoped_staff'}))


def _rules(space, key):
    from apps.groupings.scope import rules_for
    _heal(space)
    return 'rules' if rules_for(space._d13_staff, space.pk) else 'none'


def _staff_scope(space, key):
    from apps.groupings.assign import set_staff_scope
    return gated(lambda: set_staff_scope(actor(), ns(makerspace_id=space.pk, pk=0), []), key)


def _export(space, key):
    from datetime import timedelta
    from unittest import mock
    from uuid import uuid4
    from django.utils import timezone
    from apps.data_export import subject_services as services
    from apps.data_export.models import DataExportJob
    identifier, seen = uuid4(), []

    def build(job):
        seen.append(job.pk)
        raise CaseStop('r25e: stop after the switch lines')
    job = DataExportJob.objects.create(
        id=identifier, makerspace=fresh(space), requested_by=member_row(space).user, fidelity=services.SUBJECT_FIDELITY,
        object_key='data-exports/%d/subjects/%s.zip' % (space.pk, identifier),
        expires_at=timezone.now() + timedelta(hours=1),
        prepared_by_staff=key == 'member_accounts')  # staff-prepared: only the member-accounts line decides
    with mock.patch.object(services, 'build_subject_archive', side_effect=build):
        services.run_subject_export(job.pk)
    return bool(seen)



def _visible_jobs(space, key):
    """A member's own (not staff-prepared) export is listed only while the member's own export is on (fb1d07de0)."""
    from datetime import timedelta
    from uuid import uuid4
    from django.utils import timezone
    from apps.data_export import subject_services as services
    from apps.data_export.models import DataExportJob
    user, identifier = member_row(space).user, uuid4()
    DataExportJob.objects.create(
        id=identifier, makerspace=fresh(space), requested_by=user, fidelity=services.SUBJECT_FIDELITY,
        object_key='data-exports/%d/subjects/%s.zip' % (space.pk, identifier),
        expires_at=timezone.now() + timedelta(hours=1))
    return services.visible_own_jobs(user, fresh(space)).filter(pk=identifier).exists()


def seed_machine_member(space):
    seed_machine(space)
    seed_member(space)


def _supervised_open(space, key):
    """A member account (the view is member-person only) opens a session bound to an event id that does not exist."""
    from django.urls import reverse
    from tests.census.r15_support_census_D13 import machine_row
    from tests.census.r25_c_support_census_D13 import member_client, typed
    url = reverse('member-supervised-session-open', args=[machine_row(space).pk])
    return typed(member_client(space).post(url, {'event_id': 1}, format='json'), key)


def _status(space, route, pk):
    from django.urls import reverse
    response = space._d13_settings_client.get(reverse(route, args=[pk]) + '?side=zz', HTTP_X_MAKERSPACE_ID=str(space.pk))
    assert response.status_code < 500, (route, response.status_code)
    return 'refused' if response.status_code == 404 else 'reached'


def seed_member_card(space):
    from django.db import transaction
    from apps.makerspaces.member_card_services import issue_card
    seed_member(space)
    from apps.card_designs import tokens
    with transaction.atomic():
        space._d13_r25e_card = issue_card(actor(), member_row(space))
        tokens.live('member_card', space._d13_r25e_card) or tokens.mint('member_card', space._d13_r25e_card)


def seed_staff_card(space):
    from django.db import transaction
    from apps.card_designs.models import StaffCard
    from apps.card_designs.staff_card_services import issue
    made_staff_member(space)
    with transaction.atomic():
        issue(actor(), space._d13_r25c_staff)
    space._d13_r25e_staff_card = StaffCard.objects.get(membership=space._d13_r25c_staff)


def _member_print(space, key):
    return _status(space, 'admin-member-card-print-face', space._d13_r25e_card.pk)


def _staff_print(space, key):
    return _status(space, 'admin-staff-card-print-face', space._d13_r25e_staff_card.pk)


def _panel(space, key):
    from rest_framework.exceptions import NotFound
    from apps.card_designs.models import CardVerifyToken
    from apps.card_designs.views_verify_staff import _panel as panel
    token = CardVerifyToken.objects.filter(member_card=space._d13_r25e_card).order_by('-pk').values_list('token', flat=True).first()
    try:
        panel(actor(), token)
    except NotFound:
        return 'refused'
    except Exception as exc:  # noqa: BLE001 - raised after the switch line was read
        expected_answer(exc)
        return 'reached'
    return 'reached'


def seed_label(space):
    from uuid import uuid4
    from apps.devices.models import Device, DeviceCommand, LabelPrintCommand
    device = Device.objects.create(makerspace=space, name='r25e label printer', kind=Device.Kind.LABEL_PRINTER)
    command = DeviceCommand.objects.create(makerspace=space, device=device, device_key_version=device.key_version,
                                           kind='label_print', status='acknowledged')
    LabelPrintCommand.objects.create(command=command, makerspace=space, device=device, request_id=uuid4(),
                                     batch_id_snapshot=1, batch_title_snapshot='r25e', item_count_snapshot=1)
    space._d13_r25e_label = (device.pk, command.pk)


def _delivery(space, key):
    from django.apps import apps
    from django.db import transaction
    from apps.devices.label_access import delivery_target
    from apps.devices.models import Device, DeviceCommand
    device, command = space._d13_r25e_label
    batches = apps.get_model('operations', 'QrPrintBatch')._meta.db_table

    def run():
        with transaction.atomic():
            return delivery_target(fresh(space), Device.objects.get(pk=device), DeviceCommand.objects.get(pk=command))
    return queried(run, batches)


def seed_pool(space):
    from decimal import Decimal
    from apps.machines.models import MachineConsumablePool
    space._d13_r25e_pool = MachineConsumablePool.objects.create(
        makerspace=space, material='PLA', color='red', unit='grams', initial_grams=Decimal('1000'),
        remaining_grams=Decimal('1'), low_threshold_grams=Decimal('100'))


def _low_stock(space, key):
    from apps.machines.low_stock import maybe_flag_low_stock
    from apps.machines.models import MachineConsumablePool
    from apps.procurement.models import ToBuyItem
    pool = MachineConsumablePool.objects.get(pk=space._d13_r25e_pool.pk)
    ToBuyItem.objects.filter(source_pool=pool).delete()
    return queried(lambda: maybe_flag_low_stock(actor(), pool), ToBuyItem._meta.db_table)


def _reach(key, on):
    return 'reached' if on else 'refused'


def _rules_case(key):
    return D((APPS + 'groupings/scope.py', 'rules_for'), (key,), _rules, lambda _key, on: 'rules' if on else 'none',
             modules=MEMBERSHIP, features=GROUPINGS, seed=seed_scoped_staff)


SELF = ('feature:membership.self_service',)
SELF_SERVICE = APPS + 'accounts/views_self_service.py'
CASES = {
    'r25e_rules_groupings': _rules_case('feature:membership.groupings'),
    'r25e_rules_membership': _rules_case('membership'),
    'r25e_staff_scope': space_case(APPS + 'groupings/assign.py', 'set_staff_scope', ('membership',), _staff_scope,
                                   modules=MEMBERSHIP, features=GROUPINGS),
    'r25e_profile_patch': space_case(SELF_SERVICE, 'AccountProfileView.patch', SELF, _profile_patch, modules=MEMBERSHIP,
                                     seed=seed_member),
    'r25e_session_delete': space_case(SELF_SERVICE, 'AccountSessionDetailView.delete', SELF, _session_delete,
                                      modules=MEMBERSHIP, seed=seed_member),
    'r25e_venue': space_case(APPS + 'bookings/views_venue.py', 'PublicEventVenueView.get', ('events',), _venue,
                             modules=('events', 'bookings')),
    'r25e_supervised_open': space_case(APPS + 'machines/views_supervised.py', 'SupervisedSessionOpenView.post', ('events',),
                                       _supervised_open, modules=('machines', 'events'),
                                       features=('machines.supervised_sessions',), seed=seed_machine_member),
    'r25e_subject_export': value_case(APPS + 'data_export/subject_services.py', 'require_subject_access',
                                      ('feature:membership.self_export', 'member_accounts'), _export, modules=MEMBERSHIP,
                                      features=('membership.self_export',), seed=seed_member),
    'r25e_visible_jobs': value_case(APPS + 'data_export/subject_services.py', 'visible_own_jobs',
                                    ('feature:membership.self_export',), _visible_jobs,
                                    modules=MEMBERSHIP + ('member_accounts',),
                                    features=('membership.self_export',), seed=seed_member),
    'r25e_member_print': D((APPS + 'card_designs/views_print_face.py', 'MemberCardPrintFaceView.printable_card'),
                           ('feature:membership.card_desk_print',), _member_print, _reach, modules=MEMBERSHIP,
                           seed=seed_member_card),
    'r25e_staff_print': D((APPS + 'card_designs/views_staff_card_output.py', 'StaffCardPrintFaceView.printable_card'),
                          ('feature:membership.card_desk_print',), _staff_print, _reach, modules=MEMBERSHIP,
                          features=('membership.staff_cards',), seed=seed_staff_card),
    'r25e_card_panel': D((APPS + 'card_designs/views_verify_staff.py', '_panel'), ('membership',), _panel, _reach,
                         modules=MEMBERSHIP, seed=seed_member_card),
    'r25e_delivery_target': D((APPS + 'devices/label_access.py', 'delivery_target'), ('qr_print_batches',), _delivery,
                              _reach, modules=('devices', 'qr_print_batches'), seed=seed_label),
    'r25e_low_stock': D((APPS + 'machines/low_stock.py', 'maybe_flag_low_stock'), ('feature:machines.tobuy',), _low_stock,
                        _reach, modules=('machines',), seed=seed_pool),
}

SHADOW_PAIRS = (
    ('r25e_rules_membership', 'membership'),
    ('r25e_staff_scope', 'membership'),
    ('r25e_profile_patch', 'feature:membership.self_service'),
    ('r25e_session_delete', 'feature:membership.self_service'),
    ('r25e_low_stock', 'feature:machines.tobuy'),
)
