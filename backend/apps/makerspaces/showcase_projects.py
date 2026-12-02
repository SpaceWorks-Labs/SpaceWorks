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


def visible_projects(profile, *, owner):
    """Projects on this person's profile: the ones they own plus the ones they were added to."""
    rows = AccountProject.objects.filter(Q(profile=profile) | Q(teammates__user_id=profile.user_id)).distinct()
    if not owner:
        rows = rows.filter(public_visible=True)
    return rows.select_related("profile__user").prefetch_related("gallery", "teammates__user")


def _person(user, *, with_id=False, audience="owner"):
    """A person as shown on someone else's project, or None when this audience may not see them.

    Hidden profiles, restricted accounts and (for everyone but the editing team) minors are omitted, and the
    open web additionally needs the person's own public consent and a handle: a teammate must never be
    exposed to a logged-out reader through somebody else's page.
    """
    from .account_profile import display_name_for_user
    from .account_profile_minors import is_minor_account
    from .account_profile_read import account_is_listable, handle_for

    profile = getattr(user, "account_profile", None)
    if not account_is_listable(user) or (profile is not None and not profile.is_visible):
        return None
    handle = handle_for(user)
    if audience != "owner" and is_minor_account(user):
        return None
    if audience == "public" and not handle:
        return None  # decision 549: the open web shows exactly the people who hold a public handle
    person = {"display_name": display_name_for_user(user), "handle": handle,
              "avatar_url": (public_url(profile.avatar_key) or None) if profile else None}
    if with_id:
        person["account_id"] = user.pk
    return person


def project_payload(project, *, audience, viewer=None):
    """`audience`: `owner` (the owner or a teammate, who may edit), `member` (signed in) or `public`."""
    editing = audience == "owner"
    owner_user = project.profile.user
    team = []
    for row in project.teammates.all():
        person = _person(row.user, with_id=editing, audience=audience)
        if person is not None:
            team.append(person)
    payload = {
        "id": project.pk, "title": project.title, "subtitle": project.subtitle,
        "tags": project.tags, "public_visible": project.public_visible, "description": project.description,
        "links": safe_links(project.links),
        "image_url": public_url(project.image_key) or None,
        "imported": project.source_submission_id is not None,
        "status": project.status, "started_on": project.started_on, "finished_on": project.finished_on,
        "gallery": [{"id": image.pk, "image_url": public_url(image.image_key), "caption": image.caption}
                    for image in project.gallery.all()],
        "owner": _person(owner_user, with_id=editing, audience=audience), "teammates": team,
        "updated_at": project.updated_at,
    }
    if editing:
        payload["is_owner"] = viewer is not None and viewer.pk == owner_user.pk
    return payload
