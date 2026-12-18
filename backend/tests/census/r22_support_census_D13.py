"""Round 18 (support for `r22` / `r22b`): direct-reader cases for the readers the groupings / quiz / member-answers / lost-and-found /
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

TERM = 'd13r22'


def _atomic(function):
    from django.db import transaction

    def run():
        with transaction.atomic():
            return function()
    return run


def _user(space):
    return member_row(space).user


def seed_dimension(space):
    from apps.groupings.services import create_dimension
    space._d13_dimension = create_dimension(actor(), fresh(space), name='Team', ask_on_join=True)


def seed_scoped_staff(space):
    from apps.groupings.assign import set_staff_scope
    from apps.groupings.services import create_value
    from apps.makerspaces.models import MakerspaceMembership
    seed_dimension(space)
    value = create_value(actor(), space._d13_dimension, name='North')
    made_staff(space, 'technician')
    staff = MakerspaceMembership.staff_tracks.get(user=space._d13_staff, makerspace=space)
    set_staff_scope(actor(), staff, [value.pk])


def seed_quiz(space):
    from apps.forms_quiz.models import Quiz, QuizAttempt
    seed_member(space)
    space._d13_quiz = Quiz.objects.create(makerspace=space, title=TERM + ' quiz', schema={})
    space._d13_attempt = QuizAttempt.objects.create(
        makerspace=space, quiz=space._d13_quiz, membership=member_row(space), number=1, quiz_revision=1,
        status='pending_review', result={})


MEMBERSHIP = ('membership',)


def _both_expect(key, on):
    return ('reached', 'reached') if on else ('refused', 'refused')


def _twice(key, on):
    return (True, True) if on else (False, False)


def _reach_status(key, on):
    return 200 if on else 404


def _dimension_count(key, on):
    return 1 if on else 0


GROUPINGS = ('membership.groupings',)
