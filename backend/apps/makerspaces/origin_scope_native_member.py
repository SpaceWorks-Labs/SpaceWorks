"""Native `X-Makerspace-Id` on member-owned machine-watch routes (decision 1112).

A member watches, ends, signals, talks to and reads artifacts of THEIR OWN machine job. The views resolve the row
by `(owner = request.user, id)` and answer one concealed 404 for a foreign or a missing id, exactly as for a browser.
Comparing the row's space to the selection first made a foreign id answer 403 "does not match" and a missing id
403 "could not be resolved" (an existence oracle), and the start route (request id in the path) never resolved.

These routes are therefore space-neutral for the native selection only: the grant is still pinned to the selected
space, and the web resolver (`authoritative_route_resolution`, RLS, source gate) keeps the row's own target.
Staff, organization-governance and superadmin routes are not listed here.
"""

NATIVE_MEMBER_OWNED_ROUTES = frozenset({
    "member-adapter-watch-start", "member-adapter-watch-end", "member-adapter-watch-signal",
    "member-adapter-watch-frame", "member-adapter-watch-talk",
    "member-adapter-artifacts", "member-adapter-artifact-url", "member-adapter-detections",
    # Decision 1169 (FIX-W6-A): a member's own event ticket; the view resolves `(member = request.user, id)`.
    # A row-space lookup answered a missing id 403 and a foreign one 404, so the route is space-neutral instead.
    "member-event-registration-ticket",
})


def member_owned_route_targets(request, resolve):
    """`resolve(request)` unless the route is member-owned, which has no space to compare."""
    url_name = getattr(getattr(request, "resolver_match", None), "url_name", "")
    if url_name in NATIVE_MEMBER_OWNED_ROUTES:
        return url_name, set(), False, True
    return resolve(request)
