"""The stored files of cards, repairs and the shop follow their rows. Needs PostgreSQL and MinIO."""
import pytest

from apps.events.models import EventRegistration
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces import lifecycle, module_purge
from apps.makerspaces.models import Makerspace, MemberCard
from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
from apps.makerspaces.purge_object_receipts import reconcile_purge_objects
from tests.backup.space_restore_helpers import make_user, seed_space
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.file_kinds import put, seed, stored
from tests.test_makerspace_lifecycle import archive_space, make_superadmin

pytestmark = pytest.mark.django_db(transaction=True)


def _space(slug):
    from apps.backup.models import DeploymentRecoveryState

    DeploymentRecoveryState.objects.get_or_create(pk=1)
    member = make_user(f"{slug}-member")
    space, _request = seed_space(slug, member)
    keys, given_up = seed(space, member, EventRegistration.objects.get(event__makerspace=space))
    files = [*keys.values(), *((kind, f"staging/{key}") for kind, key in keys.values() if kind == "private")]
    for kind, key in files:
        put(kind, key)
    assert all(stored(*file) for file in files)
    assert not StorageQuotaReservation.objects.filter(makerspace=space).exists()  # only the rows name the files
    return space, keys, files


def test_no_file_outlives_its_space():
    with enabled_encryption():
        actor = make_superadmin("files-whole-root")
        space, _keys, files = _space("files-whole")
        other, _other_keys, kept = _space("files-other")
        pk = space.pk
        lifecycle.purge(archive_space(space, actor), actor)
        reconcile_purge_objects(makerspace_id=pk)
        assert not Makerspace.objects.filter(pk=pk).exists() and HardwareRequest.objects.filter(makerspace=other).exists()
        assert [file for file in files if stored(*file)] == []
        assert [file for file in kept if not stored(*file)] == []


@pytest.mark.parametrize("module,label", [("membership", "makerspaces.MemberCard"), ("shop", "shop.ShopProduct")])
def test_no_file_outlives_its_module(module, label):
    with enabled_encryption():
        actor = make_superadmin(f"files-{module}-root")
        space, keys, files = _space(f"files-{module}")
        space.enabled_modules = [key for key in space.enabled_modules if key != module]
        space.save(update_fields=("enabled_modules",))
        module_purge.purge_module(space, module, actor)
        kind, key = keys[label]
        assert not stored(kind, key) and not stored(kind, f"staging/{key}")
        assert all(stored(*file) for name, file in keys.items() if name != label)
        assert module != "membership" or not MemberCard.objects.filter(makerspace=space).exists()
