"""Requests-hub sources for the community desks (decision 977): lost-and-found claims and written tests awaiting grading.

Both are decided on their own desk (Members > Lost and found / Tests), so neither offers an inline decision: the row
opens that desk. Each needs MANAGE_MEMBERS plus the capability that desk answers to (`membership.lost_found`,
`membership.quizzes`), rows go through `rbac.scope_by_action`, and because a row names a PERSON it is also narrowed to
the actor's member units and groupings (decision 963). The test title is the quiz's own title, never an answer.
"""

from apps.accounts import rbac
from apps.makerspaces.member_unit_scope import narrow_user_queryset
from apps.makerspaces.membership_features import membership_feature_on

from .registry import Source, hub_row

A = rbac.Action


def _members(actor, space):
    return rbac.can(actor, A.MANAGE_MEMBERS, space.pk)


def _claims(actor, space, now):
    from apps.makerspaces.models import LostFoundItem

    rows = rbac.scope_by_action(actor, A.MANAGE_MEMBERS, LostFoundItem.objects.filter(
        makerspace=space, status="found", claim_requested_by__isnull=False))
    return narrow_user_queryset(rows, actor, space.pk, "claim_requested_by_id", A.MANAGE_MEMBERS).select_related("claim_requested_by")


LOST_FOUND_CLAIM = Source(
    key="lost_found_claim", area="people", statuses=("found",), created="claim_requested_at", requester="claim_requested_by",
    search=("description",),
    available=lambda actor, space: membership_feature_on(space, "lost_found") and _members(actor, space),
    queryset=_claims,
    project=lambda row, now: hub_row(LOST_FOUND_CLAIM, row, title=row.description, status=row.status,
                                     created_at=row.claim_requested_at or row.created_at, requester=row.claim_requested_by,
                                     now=now, tab="members", filters={"section": "lostfound"}),
)


def _grading(actor, space, now):
    from apps.forms_quiz.models import QuizAttempt

    rows = rbac.scope_by_action(actor, A.MANAGE_MEMBERS, QuizAttempt.objects.filter(makerspace=space, status="pending_review"))
    return narrow_user_queryset(rows, actor, space.pk, "membership__user_id", A.MANAGE_MEMBERS).select_related(
        "quiz", "membership__user")


QUIZ_GRADING = Source(
    key="quiz_grading", area="people", statuses=("pending_review",), created="submitted_at", requester="membership__user",
    search=("quiz__title",),
    available=lambda actor, space: membership_feature_on(space, "quizzes") and _members(actor, space),
    queryset=_grading,
    project=lambda row, now: hub_row(QUIZ_GRADING, row, title=row.quiz.title, status=row.status, created_at=row.submitted_at,
                                     requester=row.membership.user, now=now, tab="members", filters={"section": "tests"}),
)

SOURCES = (LOST_FOUND_CLAIM, QUIZ_GRADING)
