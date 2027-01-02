"""Claim policies for the COMP-4 routes (decision 980 notice board, membership pause, lost and found).

Sessions that only prove one claim hold no membership, so every member route is refused to them; the public
notice read ignores claim credentials like the other safe public projections.
"""
from django.utils.translation import gettext_noop
from apps.accounts.claim_route_types import AnonymousRead, Refused

_MEMBER = (
    ("member-space-notices", ("GET", "HEAD")),
    ("member-space-notice-dismiss", ("POST",)),
    ("member-space-notice-image", ("GET", "HEAD")),
    ("member-membership-pause", ("GET", "HEAD", "POST", "DELETE")),
    ("member-lost-found", ("GET", "HEAD")),
    ("member-lost-found-claim", ("POST",)),
)
_PUBLIC = ("public-space-notices", "public-space-notice-image")

COMP4_CLAIM_ROUTES = {
    **{(name, method): Refused(gettext_noop("claim sessions hold no membership, so they have no space notices, "
                                            "pause or lost-and-found claims"))
       for name, methods in _MEMBER for method in methods},
    **{(name, "OPTIONS"): AnonymousRead() for name, _methods in _MEMBER},
    **{(name, method): AnonymousRead() for name in _PUBLIC for method in ("GET", "HEAD", "OPTIONS")},
}
