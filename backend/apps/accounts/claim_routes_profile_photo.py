"""Claim policy for the account profile photo (JOIN-D): it is global, a claim session is scoped to ONE tenant.

Every method each route really answers is refused (the claim matrix guard demands an exact match with the URLconf);
OPTIONS stays public like every other member route.
"""

from apps.accounts.claim_route_types import AnonymousRead, Refused

_REASON = "claim sessions cannot read or act on a person's global profile photo or member card"
_METHODS = {
    "member-profile-photo": ("GET", "HEAD", "POST", "PUT", "DELETE"),
    "member-profile-photo-content": ("GET", "HEAD"),
    "member-card-photo-from-profile": ("POST",),
}

PROFILE_PHOTO_CLAIM_ROUTES = {
    **{(name, method): Refused(_REASON) for name, methods in _METHODS.items() for method in methods},
    **{(name, "OPTIONS"): AnonymousRead() for name in _METHODS},
}
