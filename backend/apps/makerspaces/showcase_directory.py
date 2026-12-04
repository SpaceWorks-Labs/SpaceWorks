"""The space skills directory and projects gallery (decisions 978-982).

Skills are SELF-DECLARED: the member's own `AccountProfile.skills` list (`name`, `level` 1 learning /
2 proficient / 3 can teach). A space lists only its own ACTIVE members, and only those whose profile is
visible and whose skills section (`show_skills`) is on -- the same switches the profile page obeys. There is
no taxonomy, certification link, verified badge or endorsement (decision 979): suggestions are simply the
names other members here already use.

Staff can hide one member's skill or one project from THIS space's lists (`ShowcaseHide`, audited by the
view). The account row is never changed, so one space's staff cannot edit a person's global profile.
"""

from collections import Counter

from django.db.models import Exists, OuterRef

from apps.inventory.public_image_storage import public_url

from .account_profile import display_name_for_user
from .account_profile_read import account_is_listable, handle_for
from .community_policy import policy_for
from .minors import current_consent, is_minor
from .models import AccountProfile, AccountProject, MakerspaceMembership, MinorProfile
from .models_showcase import ProjectTeammate, ShowcaseHide
from .showcase_projects import project_payload

PAGE_SIZE = 24
LEVELS = (1, 2, 3)


def skill_key(name):
    return " ".join((name or "").split()).casefold()[:60]


def _members(space):
    return MakerspaceMembership.objects.filter(makerspace=space, status="active", user__is_active=True).select_related(
        "user", "user__account_profile")


def _hidden_skills(space):
    """`{(membership_id, skill_key): hide_id}`."""
    rows = ShowcaseHide.objects.filter(makerspace=space, kind="skill").values_list("membership_id", "skill_key", "pk")
    return {(membership_id, key): pk for membership_id, key, pk in rows}


def _entries(profile):
    """Well-formed, de-duplicated skill rows of one profile (the JSON column is member-typed)."""
    seen, rows = set(), []
    for row in profile.skills or []:
        if not isinstance(row, dict):
            continue
        name = " ".join(str(row.get("name", "")).split())[:60]
        level = row.get("level")
        if name and level in LEVELS and skill_key(name) not in seen:
            seen.add(skill_key(name))
            rows.append({"name": name, "level": level})
    return rows


def _shown_profile(membership):
    profile = getattr(membership.user, "account_profile", None)
    if profile is None or not profile.is_visible or not profile.show_skills or not account_is_listable(membership.user):
        return None
    return profile


def directory(space, *, q="", skill="", level=None, include_hidden=False, memberships=None):
    """`(rows, facets)`: matching members with their (matching) skills, and per-skill counts for the filter."""
    hidden = _hidden_skills(space)
    q_key = skill_key(q)
    wanted = skill_key(skill)
    rows, counts, teachers, names = [], Counter(), Counter(), {}
    for membership in (memberships if memberships is not None else _members(space)):
        profile = _shown_profile(membership)
        if profile is None:
            continue
        entries = []
        for entry in _entries(profile):
            key = skill_key(entry["name"])
            hide_id = hidden.get((membership.pk, key))
            if hide_id is not None and not include_hidden:
                continue
            entries.append({**entry, "key": key, "hidden": hide_id is not None, "hide_id": hide_id})
        if not entries:
            continue
        for entry in entries:
            if not entry.get("hidden"):
                counts[entry["key"]] += 1
                teachers[entry["key"]] += entry["level"] == 3
                names.setdefault(entry["key"], entry["name"])
        if not include_hidden:  # members never see moderation fields
            entries = [{k: v for k, v in e.items() if k not in ("hidden", "hide_id")} for e in entries]
        matched = [e for e in entries if (not wanted or e["key"] == wanted) and (level is None or e["level"] == level)
                   and (not q_key or q_key in e["key"])]
        person_match = bool(q_key) and q_key in display_name_for_user(membership.user).casefold()
        if matched or (person_match and not wanted and level is None):
            rows.append({"membership_id": membership.pk, "display_name": display_name_for_user(membership.user),
                         "handle": handle_for(membership.user),
                         "avatar_url": public_url(profile.avatar_key) or None,
                         "skills": matched or entries})
    rows.sort(key=lambda row: row["display_name"].casefold())
    facets = [{"name": names[key], "key": key, "members": n, "can_teach": teachers[key]}
              for key, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:60]]
    return rows, facets


def suggestions(space, q="", limit=10):
    """Names other members here already use, most used first; `q` narrows by prefix/substring."""
    _, facets = directory(space)
    q_key = skill_key(q)
    return [f["name"] for f in facets if not q_key or q_key in f["key"]][:limit]


def _shared_gallery_projects(space, member_users, visible_members):
    from django.db.models import Q

    teammates = ProjectTeammate.objects.filter(project_id=OuterRef("pk"))
    shared = AccountProject.objects.filter(
        profile__in=visible_members, public_visible=True,
        teammates__user_id__in=visible_members.values("user_id"),
    ).filter(~Exists(teammates.exclude(user_id__in=member_users)))
    # Apply the guardian-consent rule to all project members using only this space's records.
    recorded_minors = MinorProfile.objects.filter(
        makerspace=space, cleared_at__isnull=True, user_id__in=member_users,
    ).filter(
        Q(user_id__in=shared.order_by().values("profile__user_id"))
        | Q(user_id__in=ProjectTeammate.objects.filter(project__in=shared).values("user_id")),
    ).select_related("makerspace")
    if not recorded_minors:
        return shared
    policy = policy_for(space)
    without_consent = [
        row.user_id for row in recorded_minors if is_minor(row, policy) and current_consent(row) is None
    ]
    return shared.exclude(profile__user_id__in=without_consent).filter(
        ~Exists(teammates.filter(user_id__in=without_consent)),
    )


def gallery_queryset(space, *, include_hidden=False):
    """Published projects of visible owners, with an eligible owner or teammate in this space."""
    member_users = MakerspaceMembership.objects.filter(
        makerspace=space, status="active", user__is_active=True).values("user_id")
    ok = {"is_visible": True, "show_projects": True, "user__is_active": True, "user__access_status": "active",
          "user__is_tenant_dump_stub": False}
    visible_profiles = AccountProfile.objects.filter(**ok)
    visible_members = visible_profiles.filter(user_id__in=member_users)
    owned = AccountProject.objects.filter(profile__in=visible_members)
    shared = _shared_gallery_projects(space, member_users, visible_members)
    rows = AccountProject.objects.filter(pk__in=owned.values("pk")) | AccountProject.objects.filter(
        pk__in=shared.values("pk"))
    rows = rows.filter(public_visible=True)
    if not include_hidden:
        rows = rows.exclude(pk__in=ShowcaseHide.objects.filter(
            makerspace=space, kind="project").values("project_id"))
    return rows.select_related("profile__user", "profile__user__account_profile").prefetch_related(
        "gallery", "teammates__user", "teammates__user__account_profile").order_by("-updated_at", "-pk")


def gallery_filter(rows, *, q="", tag="", status=""):
    if q:
        from django.db.models import Q
        rows = rows.filter(Q(title__icontains=q) | Q(subtitle__icontains=q) | Q(description__icontains=q))
    if status:
        rows = rows.filter(status=status)
    if tag:
        rows = rows.filter(tags__contains=[tag])
    return rows


def gallery_payload(project, viewer, hidden_ids=frozenset()):
    payload = project_payload(project, audience="member", viewer=viewer)
    payload["hidden"] = project.pk in hidden_ids
    return payload
