"""A person's pictures belong to their account, never to the restored space (aud-security r5 R1).

``MemberProfile.avatar_key`` is a copy of ``AccountProfile.avatar_key``, and an old ``MemberProject`` row names the
file of the account's project. A restore brings the names of the backup's day back, so they are set right before any
file is uploaded: a picture the person changed stays changed, and one they removed does not return.
"""

from django.db import transaction
from django.utils import timezone

from apps.makerspaces.models import MemberProfile, MemberProject
from apps.makerspaces.models_account_profile import AccountProfile


def follow_account_pictures(makerspace_id):
    """Set the restored rows right; answer how many changed. Runs after the restored rows are committed."""
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    with boundary_tenant_write(makerspace_id):
        return _avatars(makerspace_id) + _project_pictures(makerspace_id)


@transaction.atomic
def _avatars(makerspace_id):
    """Each restored row shows its account's present picture.

    The account rows are locked first, the order of a picture change (``profile_images._swap``): a change under way
    when the rows came back is finished then and is read here, and a later one finds the restored rows itself.
    """
    rows = list(MemberProfile._base_manager.filter(membership__makerspace_id=makerspace_id)
                .values_list("pk", "membership__user_id", "avatar_key"))
    current = dict(AccountProfile.objects.select_for_update().filter(
        user_id__in={user for _pk, user, _key in rows}).order_by("pk").values_list("user_id", "avatar_key"))
    stale = {}
    for pk, user, key in rows:
        if current.get(user, key) != key:
            stale.setdefault(current[user], []).append(pk)
    for key, pks in stale.items():
        # `updated_at` is the photo's revision for event photo selections (`account_profile.mirror_avatar`).
        MemberProfile._base_manager.filter(pk__in=pks).update(avatar_key=key, updated_at=timezone.now())
    return sum(map(len, stale.values()))


def _project_pictures(makerspace_id):
    """Forget the file of an old project row that the account no longer shows and that is gone from the store.

    No page reads these rows any more, so nothing is lost; uploading the file again would make a picture public that
    the person took away.
    """
    from apps.makerspaces.account_profile_purge import without_account_held
    from apps.tenant_migration import object_storage

    rows = MemberProject._base_manager.filter(profile__membership__makerspace_id=makerspace_id).exclude(image_key="")
    unheld = without_account_held(sorted(set(rows.values_list("image_key", flat=True))))
    gone = [key for key in unheld if not object_storage.object_exists("public_image", key)]
    return rows.filter(image_key__in=gone).update(image_key="", updated_at=timezone.now()) if gone else 0
