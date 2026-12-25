"""aud-security r5 R1: a restore of one space leaves every person's picture as their account has it (PostgreSQL, MinIO)."""

import pytest

from apps.backup import archive_payload, space_restore_runner as runner, space_restore_services as services
from apps.inventory import public_image_storage
from apps.makerspaces.account_profile import account_profile_for, mirror_avatar
from apps.makerspaces.models import MakerspaceMembership, MemberProfile
from apps.makerspaces.models_account_profile import AccountProfile
from apps.makerspaces.profile_images import set_avatar
from tests.backup.space_restore_helpers import make_user, put_public, read_public, seed_space
from tests.backup.test_space_restore_flow import _backup, _superadmin, restore_keys  # noqa: F401  (fixture)
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)


def _join(space, name):
    user = make_user(name)
    MakerspaceMembership.objects.create(makerspace=space, user=user, role=MakerspaceMembership.Role.CUSTOM,
                                        assigned_role=space.roles.get(slug="member"))
    return user


def _show(user, label):
    """The person sets a new picture, through the service that also deletes the old file."""
    key = f"account/{user.pk}/{label}.png"
    put_public(key, label.encode())
    set_avatar(account_profile_for(user), key)
    return key


def _restore(root, space, archive):
    op = services.request_restore(root, space, archive)
    runner.run_preview(op.pk)
    op.refresh_from_db()
    services.confirm_restore(root, op, space.slug)
    done = runner.run_apply(op.pk)
    assert done.stage == "completed", (done.error_code, done.error_detail)
    return done


def _rows(space):
    return dict(MemberProfile.objects.filter(membership__makerspace=space)
                .values_list("membership__user__username", "avatar_key"))


def test_changed_removed_and_new_pictures_survive_a_restore(restore_keys):  # noqa: F811
    with enabled_encryption():
        root = _superadmin()
        space, _request = seed_space("restore-pictures", make_user("pictures-first"))
        changed, removed = _join(space, "changed"), _join(space, "removed")
        _show(changed, "old")
        old = _show(removed, "taken-away")
        archive = _backup(space, root)
        new = _show(changed, "new")
        set_avatar(account_profile_for(removed), "")
        joined = _join(space, "joined")
        first = _show(joined, "first")

        done = _restore(root, space, archive)

        assert done.report["account_pictures_followed"] == 2
        assert read_public(new) == b"new" and read_public(first) == b"first"
        assert not public_image_storage.object_size(old)
        rows = _rows(space)
        assert (rows["changed"], rows["removed"]) == (new, "")
        for username, key in rows.items():
            profile = AccountProfile.objects.filter(user__username=username).first()
            assert profile is None or profile.avatar_key == key


def test_a_backup_with_a_missing_picture_is_made_and_restored(restore_keys, monkeypatch):  # noqa: F811
    """The person removes the picture after the rows were read and before the files are copied."""
    with enabled_encryption():
        root = _superadmin()
        space, _request = seed_space("restore-missing-picture", make_user("missing-first"))
        person = _join(space, "person")
        key = _show(person, "while-copying")
        capture = archive_payload.capture_space_objects

        def leave_first(*args, **kwargs):
            public_image_storage.delete_object(key)
            return capture(*args, **kwargs)

        monkeypatch.setattr(archive_payload, "capture_space_objects", leave_first)
        archive = _backup(space, root)
        assert [item["key"] for item in archive.manifest["storage"]["missing_pictures"]] == [key]
        monkeypatch.setattr(archive_payload, "capture_space_objects", capture)
        AccountProfile.objects.filter(user=person).update(avatar_key="")
        mirror_avatar(person, "")

        _restore(root, space, archive)

        assert _rows(space)["person"] == ""
        assert not public_image_storage.object_size(key)


def test_a_retry_after_a_failed_copy_deletes_the_files_of_removed_rows(restore_keys, monkeypatch):  # noqa: F811
    """aud-security r6 R2: storage fails after the rows are back; the retry still knows the file of the removed row."""
    from apps.backup import space_restore_objects
    from apps.inventory.models import InventoryProduct
    from apps.tenant_migration.object_storage import TenantObjectStorageError

    with enabled_encryption():
        root = _superadmin()
        space, _request = seed_space("restore-leftovers", make_user("leftovers-first"))
        archive = _backup(space, root)
        key = f"inventory/{space.pk}/after.png"
        put_public(key, b"after")
        InventoryProduct.objects.create(makerspace=space, name="After the backup", image_key=key)
        kept = _show(_join(space, "leftovers-joined"), "mine")
        real = space_restore_objects.restore_objects
        monkeypatch.setattr(space_restore_objects, "restore_objects",
                            lambda *_a, **_k: (_ for _ in ()).throw(TenantObjectStorageError("offline")))
        op = services.request_restore(root, space, archive)
        runner.run_preview(op.pk)
        op.refresh_from_db()
        services.confirm_restore(root, op, space.slug)
        failed = runner.run_apply(op.pk)
        assert failed.error_code == "objects_incomplete" and ["public_image", key] in failed.files_to_delete
        assert read_public(key) == b"after"

        monkeypatch.setattr(space_restore_objects, "restore_objects", real)
        done = runner.retry_space_objects(op.pk)
        assert done.stage == "completed" and done.files_to_delete == []
        assert not public_image_storage.object_size(key) and read_public(kept) == b"mine"
