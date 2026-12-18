"""Round 18 (`r22`: groupings, quizzes, member answers): direct-reader cases for the readers the groupings / quiz / member-answers / lost-and-found /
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


def _locked_space(space, key):
    from apps.groupings.services import locked_space
    return gated(_atomic(lambda: locked_space(fresh(space))), key)


def _join_dimensions(space, key):
    from apps.groupings.assign import join_dimensions
    return len(join_dimensions(fresh(space)))


def _clean_join(space, key):
    from apps.groupings.assign import clean_join_values
    return 'none' if clean_join_values(fresh(space), {}) is None else 'dict'


def _apply_request_values(space, key):
    from apps.groupings.assign import apply_request_values
    from apps.groupings.models import RequestGroupingValue
    return queried(lambda: apply_request_values(ns(makerspace=fresh(space)), 0), RequestGroupingValue._meta.db_table)


def _staff_scope(space, key):
    from apps.groupings.assign import set_staff_scope
    return gated(lambda: set_staff_scope(actor(), ns(makerspace_id=space.pk, pk=0), []), key)


def _rules_for(space, key):
    from apps.groupings.scope import rules_for
    return 'rules' if rules_for(space._d13_staff, space.pk) else 'none'


def _my_groupings(space, key):
    from django.urls import reverse
    from tests.return_helpers import authenticated_client
    return authenticated_client(_user(space)).get(reverse('member-my-groupings', args=[space.pk])).status_code


def _quiz_membership(space, key):
    from apps.forms_quiz.views_member import _membership
    return gated(lambda: _membership(ns(user=_user(space)), space.pk), key)


def _quiz_locked_space(space, key):
    from apps.forms_quiz.services_quiz import _locked_space
    return gated(_atomic(lambda: _locked_space(actor(), fresh(space))), key)


def _submit_attempt(space, key):
    from apps.forms_quiz.services_attempts import submit_attempt
    return gated(lambda: submit_attempt(_user(space), space._d13_quiz, []), key)


def _grade_attempt(space, key):
    from apps.forms_quiz.services_attempts import grade_attempt
    return gated(lambda: grade_attempt(actor(), space._d13_attempt, {}), key)


def _answers_feature_on(space, key):
    from apps.member_answers.store import feature_on
    return bool(feature_on(fresh(space)))


def _save_details(space, key):
    from apps.member_answers.services import save_details
    return gated(lambda: save_details(_user(space), ns(makerspace_id=space.pk, pk=0), {}), key)


def _own_details(space, key):
    from apps.member_answers.views import own_details_membership
    return gated(lambda: own_details_membership(_user(space), space.pk), key)


CASES = {
    'r22_locked_space': space_case(APPS + 'groupings/services.py', 'locked_space',
                                   ('membership', 'feature:membership.groupings'), _locked_space,
                                   modules=MEMBERSHIP, features=GROUPINGS),
    'r22_join_dimensions': D((APPS + 'groupings/assign.py', 'join_dimensions'),
                             ('membership', 'feature:membership.groupings'), _join_dimensions, _dimension_count,
                             modules=MEMBERSHIP, features=GROUPINGS, seed=seed_dimension),
    'r22_clean_join': D((APPS + 'groupings/assign.py', 'clean_join_values'), ('membership', 'feature:membership.groupings'),
                        _clean_join, lambda key, on: 'dict' if on else 'none', modules=MEMBERSHIP, features=GROUPINGS),
    'r22_apply_request_values': space_case(APPS + 'groupings/assign.py', 'apply_request_values',
                                           ('membership', 'feature:membership.groupings'), _apply_request_values,
                                           modules=MEMBERSHIP, features=GROUPINGS),
    'r22_staff_scope': space_case(APPS + 'groupings/assign.py', 'set_staff_scope',
                                  ('feature:membership.grouping_scoped_staff',), _staff_scope, modules=MEMBERSHIP,
                                  features=GROUPINGS),
    'r22_rules_for': D((APPS + 'groupings/scope.py', 'rules_for'), ('feature:membership.grouping_scoped_staff',),
                       _rules_for, lambda key, on: 'rules' if on else 'none', modules=MEMBERSHIP, features=GROUPINGS,
                       seed=seed_scoped_staff),
    'r22_my_groupings': D((APPS + 'groupings/views_member.py', 'MyGroupingsView.get'),
                          ('membership', 'feature:membership.groupings'), _my_groupings, _reach_status,
                          modules=MEMBERSHIP, features=GROUPINGS, seed=seed_member),
    'r22_quiz_membership': space_case(APPS + 'forms_quiz/views_member.py', '_membership',
                                      ('membership', 'feature:membership.quizzes'), _quiz_membership,
                                      modules=MEMBERSHIP, features=('membership.quizzes',), seed=seed_member),
    'r22_quiz_locked_space': space_case(APPS + 'forms_quiz/services_quiz.py', '_locked_space',
                                        ('membership', 'feature:membership.quizzes'), _quiz_locked_space,
                                        modules=MEMBERSHIP, features=('membership.quizzes',)),
    'r22_submit_attempt': space_case(APPS + 'forms_quiz/services_attempts.py', 'submit_attempt',
                                     ('membership', 'feature:membership.quizzes'), _submit_attempt,
                                     modules=MEMBERSHIP, features=('membership.quizzes',), seed=seed_quiz),
    'r22_grade_attempt': space_case(APPS + 'forms_quiz/services_attempts.py', 'grade_attempt',
                                    ('membership', 'feature:membership.quizzes'), _grade_attempt,
                                    modules=MEMBERSHIP, features=('membership.quizzes',), seed=seed_quiz),
    'r22_answers_feature_on': value_case(APPS + 'member_answers/store.py', 'feature_on',
                                         ('membership', 'feature:membership.member_answers'), _answers_feature_on,
                                         modules=MEMBERSHIP, features=('membership.member_answers',)),
    'r22_save_details': space_case(APPS + 'member_answers/services.py', 'save_details',
                                   ('membership', 'feature:membership.member_answers'), _save_details,
                                   modules=MEMBERSHIP, features=('membership.member_answers',), seed=seed_member),
    'r22_own_details': space_case(APPS + 'member_answers/views.py', 'own_details_membership',
                                  ('feature:membership.member_answers',), _own_details, modules=MEMBERSHIP,
                                  features=('membership.member_answers',), seed=seed_member),
}
