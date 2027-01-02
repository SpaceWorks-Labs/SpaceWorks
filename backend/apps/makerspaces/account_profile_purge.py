"""Delete a purged account's global profile and its public images (decision 305)."""

from django.utils import timezone

from .models_account_profile import AccountProfile, AccountProject
from .models_profiles import MemberProfile, MemberProject, PublicHandle
from .models_showcase import ProjectImage


def purge_account_profile(user):
    profile = AccountProfile.objects.filter(user=user).first()
    keys = set()
    if profile is not None:
        keys = {profile.avatar_key, *AccountProject.objects.filter(profile=profile).values_list("image_key", flat=True),
                *ProjectImage.objects.filter(project__profile=profile).values_list("image_key", flat=True)}
        profile.delete()  # children cascade
    # The handle is the person's public name. It is NOT freed at once (SECURITY-REVIEW L-P2): it is
    # retired into the same 30-day reservation a released handle gets, so nobody can take over a
    # purged person's address while links, share cards and caches still point at it. The redirect
    # leads nowhere (the account has no profile any more) and lapses like any other.
    from .public_profile_handles import _retire, lock_names

    current = PublicHandle.objects.filter(user=user).first()
    if current is not None:
        lock_names(current.handle)
        _retire(current, timezone.now())
        current.delete()
    from .profile_images import _release
    for key in sorted(keys - {""}):
        _release(key)


def without_account_held(keys):
    """Drop keys an account-level profile still references (decision 305).

    Migrated avatars and project images are SHARED between a legacy per-membership row and the
    account row, so purging the legacy owner's space must not delete an object the person's global
    profile still shows. The account row, not the space, now owns the object.
    """
    keys = [key for key in keys if key]
    if not keys:
        return []
    held = set(AccountProfile.objects.filter(avatar_key__in=keys).values_list("avatar_key", flat=True))
    held |= set(AccountProject.objects.filter(image_key__in=keys).values_list("image_key", flat=True))
    held |= set(ProjectImage.objects.filter(image_key__in=keys).values_list("image_key", flat=True))
    return [key for key in keys if key not in held]


def release_unnamed(keys):
    """Delete the files that no profile row, of an account or of a space, names any more.

    A moved space brings profile rows without their account rows, so the row that is dropped or
    repointed can be the only one that ever named the file. The rows of every space are asked, whatever
    space the caller is bound to; while they cannot all be seen, no file is deleted.
    """
    from apps.events.profile_photos.purge_scope import purge_dependency_scope
    from apps.tenant_rls.context import current
    keys = set(without_account_held(keys))
    if not keys:
        return
    with purge_dependency_scope():
        binding = current()
        if binding is not None and not binding.capability:
            return
        keys -= set(MemberProfile.objects.filter(avatar_key__in=keys).values_list("avatar_key", flat=True))
        keys -= set(MemberProject.objects.filter(image_key__in=keys).values_list("image_key", flat=True))
    from .profile_images import _release

    for key in sorted(keys):
        _release(key)
