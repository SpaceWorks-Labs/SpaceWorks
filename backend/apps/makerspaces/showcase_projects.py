"""Read side of member projects (decisions 978-982): who sees which project, and its payload.

One rule for every surface (profile page, public `/@handle` page, public projects list, space gallery):

* a project belongs to its OWNER and lists on each TEAMMATE's profile too (`visible_projects`);
* `public_visible` means "published" -- a draft is shown only to the owner and the teammates;
* there is no per-project audience (decision 980). Whether a person's projects section is shown at
  all is still their profile's `show_projects` switch, and whether a profile is readable is still
  `account_profile_access.can_read`.

Links are validated at write time (`clean_links`) and filtered again here, so a row written before
the rule existed can never render a `javascript:` href.
"""

from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.db.models import Q

from apps.inventory.public_image_storage import public_url

from .models_account_profile import AccountProject

MAX_LINKS = 10


def clean_link(url):
    """The URL if it is http(s) with a host and no credentials, else None."""
    try:
        parts = urlsplit((url or "").strip())
    except ValueError:
        return None
    if parts.scheme in ("http", "https") and parts.hostname and not parts.username and not parts.password:
        return url.strip()
    return None


def safe_links(rows):
    result = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        url = clean_link(row.get("url", ""))
        if url:
            result.append({"label": str(row.get("label") or row.get("kind") or "")[:60], "url": url})
    return result[:MAX_LINKS]


def exclude_owners_without_guardian_consent(rows):
    from .account_profile_minors import guardian_consented
    from .models import MinorProfile

    recorded_minors = MinorProfile.objects.filter(cleared_at__isnull=True).order_by().values("user_id")
    owner_ids = rows.order_by().values("profile__user_id")
    candidates = get_user_model().objects.filter(pk__in=recorded_minors).filter(pk__in=owner_ids)
    # Filter before pagination so neither the projects nor their count reveal a minor's work.
    return rows.exclude(profile__user_id__in=[user.pk for user in candidates if not guardian_consented(user)])


def visible_projects(profile, *, owner, public=False):
    """Projects on this person's profile: the ones they own plus the ones they were added to."""
    rows = AccountProject.objects.filter(Q(profile=profile) | Q(teammates__user_id=profile.user_id)).distinct()
    if not owner:
        rows = rows.filter(public_visible=True)
    if public:
        rows = exclude_owners_without_guardian_consent(rows)
    return rows.select_related("profile__user").prefetch_related("gallery", "teammates__user")


def _person(user, *, audience):
    """A project person card, subject to account standing, visibility and audience.

    Only editors see minor teammates. A public card requires a public handle (decision 549).
    """
    from .account_profile import display_name_for_user, public_display_name_for_user
    from .account_profile_minors import is_minor_account
    from .account_profile_read import account_is_listable, handle_for

    profile = getattr(user, "account_profile", None)
    if not account_is_listable(user) or (profile is not None and not profile.is_visible):
        return None
    handle = handle_for(user)
    if audience != "owner" and is_minor_account(user):
        return None
    if audience == "public":
        if not handle:
            return None
        display_name = public_display_name_for_user(user, handle)
    else:
        display_name = display_name_for_user(user)
    person = {"display_name": display_name, "handle": handle,
              "avatar_url": (public_url(profile.avatar_key) or None) if profile else None}
    if audience == "owner":
        person["account_id"] = user.pk
    return person


def project_payload(project, *, audience, viewer=None):
    """`audience`: `owner` (the owner or a teammate, who may edit), `member` (signed in) or `public`."""
    public = audience == "public"
    owner_user = project.profile.user
    team = []
    for row in project.teammates.all():
        person = _person(row.user, audience=audience)
        if person is not None:
            team.append(person)
    gallery = []
    for image in project.gallery.all():
        item = {"image_url": public_url(image.image_key), "caption": image.caption}
        if not public:
            item["id"] = image.pk
        gallery.append(item)
    payload = {
        "title": project.title, "subtitle": project.subtitle, "description": project.description,
        "tags": project.tags, "links": safe_links(project.links),
        "image_url": public_url(project.image_key) or None,
        "status": project.status, "started_on": project.started_on, "finished_on": project.finished_on,
        "gallery": gallery, "owner": _person(owner_user, audience=audience), "teammates": team,
    }
    if not public:
        payload.update({
            "id": project.pk, "public_visible": project.public_visible,
            "imported": project.source_submission_id is not None, "updated_at": project.updated_at,
        })
    if audience == "owner":
        payload["is_owner"] = viewer is not None and viewer.pk == owner_user.pk
    return payload
