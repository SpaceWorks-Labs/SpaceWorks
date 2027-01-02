"""Membership, event-audience, machine-standing and staff-settings readers (on / off / restored).

The REAL reader runs. Readers that write also assert that the switched-off answer left no audit row. Registered
through `r14_cases_census_D13.lane_modules()`. Django is imported lazily.
"""
from unittest import mock

from tests.census.r14_support_census_D13 import reached_or_refused, truthy
from tests.census.r16_support_census_D13 import invalid
from tests.census.r18_support_census_D13 import APPS, D, actor, fresh, gated, made_staff, member_row, ns, seed_member
from tests.census.r25_c_support_census_D13 import typed

ADMIN = APPS + 'admin_api/'
EVENTS = APPS + 'events/registration_access.py'


def seed_legacy_grace(space):
    """An auto-renewing term that ended yesterday and carries no snapshotted grace date."""
    from datetime import timedelta
    from django.utils import timezone
    from apps.makerspaces.models import MembershipPlan, MembershipTerm
    seed_member(space)
    plan = MembershipPlan.objects.create(makerspace=space, name='d13 grace', interval='monthly', auto_renew=True,
                                         renewal_grace_days=10)
    now = timezone.now()
    MembershipTerm.objects.create(membership=member_row(space), plan=plan, starts_at=now - timedelta(days=31),
                                  ends_at=now - timedelta(days=1))


def _grace_chip(space, key):
    from apps.admin_api.member_register_filters import term_chip_member_ids
    return space._d13_member.pk in {row['pk'] for row in term_chip_member_ids(fresh(space), 'grace')}


def _event_default(space, key):
    from apps.admin_api.serializers_makerspace_mutations import MakerspaceMutationMixin
    return invalid(lambda: MakerspaceMutationMixin()._validate_event_default(
        fresh(space), {'event_default_registration_audience': 'members'}, 'accounts'))


def _refuse_audience(space, key):
    from apps.events.registration_access import refuse_members_audience
    return invalid(lambda: refuse_members_audience(fresh(space), 'members', 'accounts'))


def seed_members_default(space):
    from apps.makerspaces.models import Makerspace
    Makerspace.objects.filter(pk=space.pk).update(event_default_registration_audience='members')


def _default_audience(space, key):
    from apps.events.registration_access import effective_default_audience
    answer = effective_default_audience(fresh(space))
    assert fresh(space).event_default_registration_audience == 'members'  # the stored choice is never rewritten
    return answer


def seed_machine_type(space):
    from tests.census.usage_world_census_D13 import machine
    space._d13_type = machine(space)[0]


def _job_settings(space, key):
    from django.db import transaction
    from apps.admin_api.views_machine_job_board import JobSettingsView

    def resolve():
        # The shared visibility helper refuses first while the module is off; it is stood in for here so that the
        # locked check inside `resolve` has to refuse on its own.
        with transaction.atomic(), mock.patch('apps.admin_api.views_machine_job_board._visible_makerspace',
                                              side_effect=lambda actor, space_id, action=None: fresh(space)):
            JobSettingsView().resolve(ns(user=actor()), space.pk, space._d13_type.pk, write=True)
    return gated(resolve, key)


def seed_no_machine_staff(space):
    made_staff(space, 'inventory_manager')


def _standing(space, key):
    """'refused' for the typed module-off 404; with the module on the standing-without-action 403."""
    from rest_framework.exceptions import PermissionDenied
    from apps.admin_api.views_machines import _require_space_standing
    from apps.machines.access_scoping import can_see_machines
    assert not can_see_machines(space._d13_staff, space.pk)

    def call():
        try:
            _require_space_standing(space._d13_staff, space.pk)
        except PermissionDenied:
            return
        raise AssertionError('standing without a machine action must be refused')
    return gated(call, key)


def _erasure_state(space, key):
    from apps.admin_api.views_member_privacy_requests import _state
    return _state(actor(), fresh(space), space._d13_member.user)['can_record_erasure']


def seed_card(space):
    from tests.census.r25_e_misc_census_D13 import seed_member_card
    seed_member_card(space)


def _card_filter(space, key):
    from apps.admin_api.views_memberships import _filter_by_card
    from apps.makerspaces.models import MakerspaceMembership
    request = ns(query_params={'has_active_card': 'true'}, user=actor())

    def count():
        rows = _filter_by_card(request, fresh(space), MakerspaceMembership.objects.filter(makerspace=space))
        assert list(rows.values_list('pk', flat=True)) == [space._d13_member.pk]
    return gated(count, key)


def seed_setup_rows(space):
    from apps.makerspaces.models import MakerspaceWaiver, MembershipPlan
    MembershipPlan.objects.create(makerspace=space, name='d13 setup', interval='monthly')
    MakerspaceWaiver.objects.create(makerspace=space, version='d13', body='Be careful', is_active=True)


def _setup_state(space, key):
    from django.urls import reverse
    response = space._d13_settings_client.get(reverse('admin-makerspace-setup-state', args=[space.pk]))
    assert response.status_code == 200, response.data
    return (response.data['plan_created'], response.data['waiver_published'])


def _setup_expect(key, on):
    return (True, True) if on else (None, None)


def _eraser_patch(space, key):
    """The locked re-check: the unlocked admission (`_space`) already passed when the switch went off."""
    from django.urls import reverse
    from apps.audit.models import AuditLog
    from apps.card_designs import views_image_adapter
    url = reverse('admin-image-adapter', args=[space.pk])
    before = AuditLog.objects.filter(makerspace=space).count()
    with mock.patch.object(views_image_adapter, '_space', lambda user, makerspace_id: fresh(space)):
        response = space._d13_settings_client.patch(url, {'clear': True}, format='json')
    answer = typed(response, key)
    if answer == 'refused':
        assert AuditLog.objects.filter(makerspace=space).count() == before
    else:
        assert response.status_code == 200, response.data
    return answer


CASES = {
    'r25j_grace_chip': D((ADMIN + 'member_register_filters.py', 'term_chip_member_ids'),
                         ('feature:membership.auto_renew',), _grace_chip, truthy, modules=('membership',),
                         features=('membership.auto_renew',), seed=seed_legacy_grace),
    'r25j_event_default': D((ADMIN + 'serializers_makerspace_mutations.py',
                             'MakerspaceMutationMixin._validate_event_default'), ('membership',), _event_default,
                            reached_or_refused, modules=('events',)),
    'r25j_refuse_audience': D((EVENTS, 'refuse_members_audience'), ('membership',), _refuse_audience,
                              reached_or_refused, modules=('events',)),
    'r25j_default_audience': D((EVENTS, 'effective_default_audience'), ('membership',), _default_audience,
                               lambda key, on: 'members' if on else 'accounts', modules=('events',),
                               features=('events.account_registration',), seed=seed_members_default),
    'r25j_job_settings': D((ADMIN + 'views_machine_job_board.py', 'JobSettingsView.resolve'), ('machine_service',),
                           _job_settings, reached_or_refused, modules=('machines',), seed=seed_machine_type),
    'r25j_standing': D((ADMIN + 'views_machines.py', '_require_space_standing'), ('machines',), _standing,
                       reached_or_refused, seed=seed_no_machine_staff),
    'r25j_erasure_state': D((ADMIN + 'views_member_privacy_requests.py', '_state'), ('feature:membership.erasure',),
                            _erasure_state, truthy, modules=('membership',), features=('membership.erasure',),
                            seed=seed_member),
    'r25j_card_filter': D((ADMIN + 'views_memberships.py', '_filter_by_card'), ('membership',), _card_filter,
                          reached_or_refused, seed=seed_card),
    'r25j_setup_state': D((ADMIN + 'views_setup_state.py', 'MakerspaceSetupStateView.get'), ('membership',),
                          _setup_state, _setup_expect, seed=seed_setup_rows),
    'r25j_eraser_patch': D((APPS + 'card_designs/views_image_adapter.py', 'SpaceImageAdapterView.patch'),
                           ('feature:cards.photo_cutout',), _eraser_patch, reached_or_refused,
                           modules=('membership',), features=('cards.photo_cutout',)),
}
