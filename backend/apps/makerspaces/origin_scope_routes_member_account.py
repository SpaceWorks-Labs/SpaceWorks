"""Account-wide member routes a native member grant may call with `X-Makerspace-Id` (decision 1095).

These views act only on `request.user`'s own rows (their organization membership, projects, achievements and
timeline). There is no space to compare, so the route is space-neutral: the selected makerspace still pins the
grant (active attested grant + a live community membership there), exactly like `auth-me`. Ownership is still
enforced by each view, so a foreign or missing id answers the same 404 as on the browser.

Deliberately NOT here: organization governance (org-derived authority is web-only), every staff route and
every superadmin route; those stay unrecognized, so the header is refused for them.
"""

NATIVE_HEADER_GLOBAL_ROUTES = {
    "member-organizations", "member-organization-leave",
    "member-global-profile", "member-global-profile-handle", "member-global-profile-image",
    "member-global-profile-timeline", "member-global-profile-timeline-detail",
    "member-global-profile-achievements", "member-global-profile-achievement-detail",
    "member-global-profile-project-import",
    "member-projects", "member-project", "member-project-teammate-search",
    "member-project-teammates", "member-project-teammate", "member-project-banner",
    "member-project-pending-invites", "member-project-pending-invite",
    "member-project-gallery", "member-project-gallery-image",
    "member-project-notices", "member-project-invite", "member-project-block",
}
