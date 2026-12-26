"""Round 18 (`r22b`: register, search, plan rules, hub sources and the rest): direct-reader cases for the readers the groupings / quiz / member-answers / lost-and-found /
showcase / notice-board lanes added.

Same contract as rounds 15-19 (the REAL reader runs for a `world` tenant on / off / restored through `reader_cycle`,
`expect` is the reader's documented contract). Observation helpers: `gated` / `gated_any` (typed switch refusal vs went
on), `queried(function, table)` (the on-phase body ran SQL against the table its switch guards), `payload_has`
(a section present), `sentinel` / truthy (the switch's own return value). Django is imported lazily.
"""
from tests.census.r18_support_census_D13 import (
    APPS, D, actor, feat, fresh, gated, gated_any, http_gated, made_staff, member_row, ns, payload_has, queried,
    reached_or_refused, seed_member, sentinel, space_case, truthy, value_case,
)
from tests.census.r22_support_census_D13 import (  # noqa: F401
    GROUPINGS, MEMBERSHIP, TERM, _atomic, _both_expect, _dimension_count, _reach_status, _twice, _user,
    seed_dimension, seed_quiz, seed_scoped_staff,
)


def _profile(space, key):
    from apps.admin_api.member_activity_membership import membership_profile
    from apps.makerspaces.models import MembershipFreeze

    def run():
        return membership_profile(actor(), fresh(space), _user(space))
    if key == 'feature:membership.freeze':
        return queried(run, MembershipFreeze._meta.db_table)
    section = {'machines': 'certifications', 'feature:membership.quizzes': 'quizzes_passed',
               'feature:membership.lost_found': 'lost_found_claims'}[key]
    return payload_has(run, section)


def _register_groupings(space, key):
    from apps.admin_api.member_register_filters import _apply_groupings
    from apps.makerspaces.models import MakerspaceMembership
    rows = MakerspaceMembership.objects.filter(makerspace=space)
    total = rows.count()
    kept = len(list(_apply_groupings(rows, {'smart_group': '999999'}, fresh(space))))
    return 'narrowed' if total and kept == 0 else 'full'


def _search_source(function, model_path):
    def call(space, key):
        from importlib import import_module
        from apps.admin_api import search_sources_r3
        module, _, name = model_path.rpartition('.')
        model = getattr(import_module(module), name)
        return queried(lambda: getattr(search_sources_r3, function)([], actor(), fresh(space), TERM, 5),
                       model._meta.db_table)
    return call


def _plan_order(space, key):
    from apps.admin_api import serializers_membership_plan_rules as rules
    return gated(lambda: rules._gate(fresh(space), {'join_order': 'd13-changed'}, rules.ORDER_FIELDS, 'join_order',
                                     ns()), key)


def _renewal_group(space, key):
    from apps.admin_api import serializers_membership_plan_rules as rules
    group = ns(pk=1, makerspace_id=space.pk, archived_at=None)
    run = lambda: rules._validate_renewal_smart_group({'renewal_smart_group': group}, None, fresh(space))  # noqa: E731
    return gated_any(run) if key == 'membership' else gated(run, key)


def _unhold(space, key):
    return http_gated(space, key, 'post', 'admin-membership-request-unhold', args=(space.pk, 999999))


def _walk_in_file(space, key):
    return http_gated(space, key, 'post', 'admin-walk-in-file-presign', args=(space.pk,))


def _lifecycle_mail(space, key):
    from apps.integrations.reminder_nudges import _lifecycle_mail
    return bool(_lifecycle_mail(fresh(space)))


def _eligible_memberships(space, key):
    from apps.integrations.reminder_routing import eligible_memberships
    from apps.makerspaces.models import MembershipPlan
    return queried(lambda: list(eligible_memberships(fresh(space), 'renewal_due')), MembershipPlan._meta.db_table)


def _notifications_on(space, key):
    from apps.integrations.reminder_views import _notifications_on
    return gated(lambda: _notifications_on(space.pk), key)


def _live_counts(space, key):
    from apps.makerspaces.public_page_live_counts import live_counts
    return sentinel(lambda: live_counts(fresh(space), {'show_events_this_month': True}), None)


def _announce(space, key):
    from datetime import timedelta
    from django.utils import timezone
    from apps.notifications.notices import _announce_if_due
    from apps.notifications.models_broadcasts import MemberBroadcast
    from tests.census.r18_support_census_D13 import touched
    now = timezone.now()
    notice = ns(pinned=True, announced_at=None, starts_at=now - timedelta(days=1), title='t', body='b', pk=0,
                removed_at=None, ends_at=None, unit_id=None, save=lambda **kwargs: None)
    return touched(lambda: _announce_if_due(actor(), fresh(space), notice, now),
                   MemberBroadcast._meta.db_table, 'apps.notifications.notices')


def _downtime_available(space, key):
    from apps.operations.schedule_comp1 import downtime_available
    return bool(downtime_available(actor(), fresh(space)))


def _hub(attr):
    def call(space, key):
        from apps.operations.requests_hub import sources_community
        return bool(getattr(sources_community, attr).available(actor(), fresh(space)))
    return call


def _hub_both(space, key):
    from apps.operations.requests_hub import sources_community
    return tuple(bool(source.available(actor(), fresh(space)))
                 for source in (sources_community.LOST_FOUND_CLAIM, sources_community.QUIZ_GRADING))


def _loans_available(space, key):
    from apps.operations.schedule_loans import loans_available
    return bool(loans_available(actor(), fresh(space)))


def _work_order(space, key):
    from apps.operations.requests_hub.sources_safety_ops import _work_order_available
    return bool(_work_order_available(actor(), fresh(space)))


def _action_space_ledger(space, key):
    from apps.accounts import rbac
    from apps.payments.l5_gates import action_space
    from tests.census.r18_dual_census_D13 import both
    return both(space, key, lambda user: action_space(ns(user=user), space.pk, rbac.Action.RECORD_PAYMENT, feat(key)))


CASES = {
    'r22_profile': space_case(APPS + 'admin_api/member_activity_membership.py', 'membership_profile',
                              ('feature:membership.freeze', 'machines', 'feature:membership.quizzes',
                               'feature:membership.lost_found'), _profile, modules=('membership', 'machines'),
                              features=('membership.freeze', 'membership.quizzes', 'membership.lost_found'),
                              seed=seed_member),
    'r22_register_groupings': D((APPS + 'admin_api/member_register_filters.py', '_apply_groupings'),
                                ('membership', 'feature:membership.groupings'), _register_groupings,
                                lambda key, on: 'narrowed' if on else 'full', modules=MEMBERSHIP, features=GROUPINGS,
                                seed=seed_member),
    'r22_search_donations': space_case(APPS + 'admin_api/search_sources_r3.py', '_donations',
                                       ('feature:finance.donations',),
                                       _search_source('_donations', 'apps.payments.donations.models.Donation'),
                                       features=('finance.donations',)),
    'r22_search_lost_found': space_case(APPS + 'admin_api/search_sources_r3.py', '_lost_found',
                                        ('feature:membership.lost_found',),
                                        _search_source('_lost_found', 'apps.makerspaces.models.LostFoundItem'),
                                        modules=MEMBERSHIP, features=('membership.lost_found',)),
    'r22_search_quizzes': space_case(APPS + 'admin_api/search_sources_r3.py', '_quizzes',
                                     ('feature:membership.quizzes',),
                                     _search_source('_quizzes', 'apps.forms_quiz.models.Quiz'),
                                     modules=MEMBERSHIP, features=('membership.quizzes',)),
    'r22_search_volunteers': space_case(APPS + 'admin_api/search_sources_r3.py', '_volunteers',
                                        ('feature:membership.volunteer_credit',),
                                        _search_source('_volunteers', 'apps.makerspaces.models.VolunteerHourEntry'),
                                        modules=MEMBERSHIP, features=('membership.volunteer_credit',)),
    'r22_plan_order': space_case(APPS + 'admin_api/serializers_membership_plan_rules.py', '_gate',
                                 ('feature:membership.join_order',), _plan_order, modules=MEMBERSHIP,
                                 features=('membership.join_order',)),
    'r22_renewal_group': space_case(APPS + 'admin_api/serializers_membership_plan_rules.py',
                                    '_validate_renewal_smart_group', ('membership', 'feature:membership.groupings'),
                                    _renewal_group, modules=MEMBERSHIP, features=GROUPINGS),
    'r22_unhold': space_case(APPS + 'admin_api/views_join_hold.py', 'JoinRequestUnholdView.post', MEMBERSHIP, _unhold,
                             modules=MEMBERSHIP),
    'r22_walk_in_file': space_case(APPS + 'admin_api/views_walk_in_files.py', '_space', MEMBERSHIP, _walk_in_file,
                                   modules=MEMBERSHIP),
    'r22_lifecycle_mail': value_case(APPS + 'integrations/reminder_nudges.py', '_lifecycle_mail',
                                     ('feature:membership.lifecycle_mail',), _lifecycle_mail, modules=MEMBERSHIP),
    'r22_eligible_memberships': space_case(APPS + 'integrations/reminder_routing.py', 'eligible_memberships',
                                           ('membership', 'feature:membership.groupings'), _eligible_memberships,
                                           modules=MEMBERSHIP, features=GROUPINGS),
    'r22_notifications_on': space_case(APPS + 'integrations/reminder_views.py', '_notifications_on',
                                       ('notifications',), _notifications_on),
    'r22_live_counts': space_case(APPS + 'makerspaces/public_page_live_counts.py', 'live_counts', ('events',),
                                  _live_counts),
    'r22_announce': space_case(APPS + 'notifications/notices.py', '_announce_if_due',
                               ('membership', 'feature:membership.broadcasts'), _announce,
                               modules=('membership', 'notifications', 'email'), features=('membership.broadcasts',)),
    'r22_downtime_available': value_case(APPS + 'operations/schedule_comp1.py', 'downtime_available', ('machines',),
                                         _downtime_available),
    'r22_hub_lost_found': value_case(APPS + 'operations/requests_hub/sources_community.py', '',
                                     ('feature:membership.lost_found',), _hub('LOST_FOUND_CLAIM'), modules=MEMBERSHIP),
    'r22_hub_quizzes': value_case(APPS + 'operations/requests_hub/sources_community.py', '',
                                  ('feature:membership.quizzes',), _hub('QUIZ_GRADING'), modules=MEMBERSHIP),
    'r22_hub_community': D((APPS + 'operations/requests_hub/sources_community.py', ''), MEMBERSHIP, _hub_both, _twice,
                           modules=MEMBERSHIP, features=('membership.lost_found', 'membership.quizzes')),
    'r22_work_order_machines': value_case(APPS + 'operations/requests_hub/sources_safety_ops.py',
                                          '_work_order_available', ('feature:machines.maintenance',), _work_order,
                                          modules=('machines',)),
    'r22_work_order_inventory': value_case(APPS + 'operations/requests_hub/sources_safety_ops.py',
                                           '_work_order_available', ('feature:inventory.maintenance',), _work_order),
    'r22_work_order_rooms': value_case(APPS + 'operations/requests_hub/sources_safety_ops.py',
                                       '_work_order_available', ('feature:bookings.room_maintenance',), _work_order,
                                       modules=('bookings',)),
    'r22_action_space_ledger': D((APPS + 'payments/l5_gates.py', 'action_space'), ('feature:finance.ledger',),
                                 _action_space_ledger, _both_expect, features=('finance.ledger',),
                                 seed=lambda space: made_staff(space, 'technician')),
    'r22_loans_available': value_case(APPS + 'operations/schedule_loans.py', 'loans_available',
                                      ('feature:loans.enabled',), _loans_available),
}
