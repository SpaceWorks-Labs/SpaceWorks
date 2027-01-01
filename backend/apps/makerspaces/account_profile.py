"""The account-level profile: creation, the owner's writes and the audit trail (decisions 302-305).

Creation is lazy (`account_profile_for`). The first creation queues the open-profile notice and
auto-claims the username as a handle when eligible (305c addendum).
"""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.translation import gettext

from apps.accounts.account_kind_guards import require_member_account
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.presence.models import PresenceSession

from .models_account_profile import ACTIVITY_TOGGLES, SECTION_TOGGLES, AccountProfile

CONTENT_FIELDS = (
    "headline", "status", "status_note", "institution", "bio", "domains", "skills", "links",
    "interests", "languages", "education",
)
SWITCH_FIELDS = (*SECTION_TOGGLES, *ACTIVITY_TOGGLES)


def display_name_for_user(user):
    return user.display_name or user.get_full_name().strip() or user.username


def public_display_name_for_user(user, handle):
    """A public label derived from the person's name or public handle."""
    return user.display_name or user.get_full_name().strip() or handle or gettext("Member")


def public_display_name_for_snapshot(name, user):
    """Keep a captured name unless it matches the account's login username."""
    if user is not None and (name or "").strip().casefold() == user.username.casefold():
        return public_display_name_for_user(user, None)
    return name


def lock_profile_spaces(user, *, makerspace=None):
    """Lock the spaces a profile write touches, before the person's own row. Returns the ids that take pointer rows.

    Every caller that holds a transaction calls this first, so that all spaces are locked in one go.
    `makerspace` is the space the write is recorded in; it refuses when closed. The person's other spaces only
    receive a pointer row, so a moving, paused or archived one is left out instead of refusing the profile.
    """
    open_ids = set()
    if not AccountProfile.objects.filter(user=user).exists():
        open_ids = _open_spaces(user)
    # A new profile also turns the presence display's generation where its owner is checked in.
    present = set() if AccountProfile.objects.filter(user=user).exists() else writable_space_ids(
        PresenceSession.objects.filter(account=user, ended_at=None).values("makerspace_id"))
    lock_makerspaces(open_ids | present | {makerspace.pk if makerspace else None}, role="write")
    return open_ids


def _open_spaces(user):
    from .models import MakerspaceMembership
    from .models_profiles import MemberProfile

    member_of = MakerspaceMembership.all_tracks.filter(user=user, status="active", track="community").exclude(
        pk__in=MemberProfile.objects.filter(membership__user=user).values("membership_id"))
    return writable_space_ids(member_of.values("makerspace_id"))


def writable_space_ids(space_ids):
    """Those of `space_ids` that take writes now; a moving, paused, read-only or archived space is left out."""
    from rest_framework.exceptions import NotFound

    from apps.core.makerspace_admission import assert_gates, require_servable
    from apps.tenant_migration.gate_errors import SourceMigrationGateError

    from .models import Makerspace

    found = set()
    for space in Makerspace.objects.filter(pk__in=space_ids).order_by("pk"):
        try:
            assert_gates([space.pk])
            require_servable({space.pk: space}, [space.pk])
        except (NotFound, SourceMigrationGateError):
            continue
        found.add(space.pk)
    return found


@transaction.atomic
def ensure_legacy_pointers(user):
    """One empty legacy `MemberProfile` per ACTIVE membership, as an identity token (decision 305).

    Stored references (page team members, event website revisions, event photo selections, certificate
    print sources) name a `MemberProfile` row, and published revisions are immutable, so they cannot be
    re-pointed. The row carries no content of its own: visibility comes from the account profile
    (`public_profile_access.profile_is_public`) and the photo from the avatar mirrored by `mirror_avatar`.
    """
    open_ids = _open_spaces(user)
    lock_makerspaces(open_ids, role="write")
    _write_pointers(user, open_ids)


def _write_pointers(user, open_ids):
    from .models import MakerspaceMembership

    for membership in MakerspaceMembership.all_tracks.filter(
        user=user, status="active", track="community", makerspace_id__in=open_ids,
    ):
        ensure_legacy_pointer(membership)


def ensure_legacy_pointer(membership):
    """The one token for ONE membership. Idempotent; called by membership activation and lazily."""
    from .models_profiles import MemberProfile

    avatar = getattr(AccountProfile.objects.filter(user_id=membership.user_id).first(), "avatar_key", "")
    return MemberProfile.objects.get_or_create(membership=membership, defaults={"avatar_key": avatar})[0]


def mirror_avatar(user, object_key):
    """Keep the pointer rows' `avatar_key` equal to the account avatar for photo-source consumers.

    Returns the keys those rows named before, so the caller can delete the ones nothing names now.
    """
    from .models_profiles import MemberProfile

    from django.utils import timezone

    # `updated_at` doubles as the photo-source revision of event photo selections, so it moves too.
    rows = MemberProfile.objects.filter(membership__user=user)
    replaced = set(rows.values_list("avatar_key", flat=True)) - {object_key, ""}
    rows.update(avatar_key=object_key, updated_at=timezone.now())
    return replaced


def accounts_without_profile():
    """Whose missing profile an update and the hourly sweep open: active member accounts, never a walk-in (F63).

    A walk-in has no sign-in of its own; the profile opens once the person takes the account over.
    """
    return get_user_model().objects.filter(
        account_kind="member", is_active=True, is_walk_in=False, retired_at__isnull=True, merged_into__isnull=True,
        account_profile__isnull=True).order_by("pk")


def account_profile_for(user):
    """The account's profile row, created on demand; a new row claims the default handle."""
    require_member_account(user)
    profile = AccountProfile.objects.filter(user=user).first()
    if profile is not None:
        return profile
    with transaction.atomic():
        open_ids = lock_profile_spaces(user)
        # Handle claims and membership changes lock the user before writing their dependent rows.
        user = get_user_model().objects.select_for_update(no_key=True).get(pk=user.pk)
        require_member_account(user)
        # H5 / decision 336b: a profile is open by default, so its owner is told once (the hourly
        # notice sweep), however the row came to exist -- sign-up, backfill or a lazy read.
        profile, created = AccountProfile.objects.get_or_create(user=user, defaults={"open_notice_pending": True})
        if created:
            _write_pointers(user, open_ids)
            from .public_profile_handles import claim_default_handle

            claim_default_handle(user)
            audit.record(user, "member.profile_opened", target=user, meta={})
    return profile


@transaction.atomic
def save_profile(user, data, *, makerspace=None):
    """Apply a partial update; a `projects` list replaces the project list."""
    require_member_account(user)
    lock_profile_spaces(user, makerspace=makerspace)
    account_profile_for(user)
    profile = AccountProfile.objects.select_for_update().get(user=user)
    before = {name: getattr(profile, name) for name in SWITCH_FIELDS}
    project_count_before = profile.projects.count()
    fields = []
    for field in (*CONTENT_FIELDS, *SWITCH_FIELDS):
        if field in data:
            setattr(profile, field, data[field])
            fields.append(field)
    if "github_username" in data and data["github_username"].strip() != profile.github_username:
        # A new username invalidates the cached count outright: leaving the previous account's total
        # under someone else's name would be a false claim, not stale data.
        profile.github_username = data["github_username"].strip()
        profile.github_contributions = None
        profile.github_synced_at = None
        fields += ["github_username", "github_contributions", "github_synced_at"]
        if profile.github_username:
            from .profile_github_queue import queue_verification

            queue_verification(user.pk)  # decision 338: verify now, not at tomorrow's sweep
    if fields:
        profile.save(update_fields=[*dict.fromkeys(fields), "updated_at"])
    if "projects" in data:
        from .profile_projects import save_projects

        save_projects(profile, data["projects"])
    sections = sorted(name for name in (*SECTION_TOGGLES, *ACTIVITY_TOGGLES) if getattr(profile, name) != before[name])
    audit.record(
        user, "member.profile_updated", makerspace=makerspace, target=user,
        meta={
            "fields": sorted(set(fields)),
            "sections_changed": sections,
            "attended_events_shown": profile.show_events,
            "attended_events_changed": "show_events" in sections,
            "certifications_shown": profile.show_certifications,
            "projects_before": project_count_before,
            "projects_after": profile.projects.count(),
        },
    )
    return profile
