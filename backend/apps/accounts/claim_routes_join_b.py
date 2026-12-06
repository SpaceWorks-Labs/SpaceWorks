"""Claim policies for the test (quiz) member routes (JOIN-B2). A claim session holds no membership, so all are refused."""
from django.utils.translation import gettext_noop
from apps.accounts.claim_route_types import AnonymousRead, Refused

_MEMBER = (
    ("member-quizzes", ("GET", "HEAD")),
    ("member-quiz", ("GET", "HEAD")),
    ("member-quiz-attempts", ("GET", "HEAD", "POST")),
)

JOIN_B_CLAIM_ROUTES = {
    **{(name, method): Refused(gettext_noop("claim sessions hold no membership, so they cannot take tests"))
       for name, methods in _MEMBER for method in methods},
    **{(name, "OPTIONS"): AnonymousRead() for name, _methods in _MEMBER},
    # Grouping values belong to a membership; a claim session holds none (decision 960, integrated here).
    **{("member-my-groupings", method): Refused(gettext_noop("claim sessions hold no membership, so they have no grouping values"))
       for method in ("GET", "HEAD")},
    ("member-my-groupings", "OPTIONS"): AnonymousRead(),
}
