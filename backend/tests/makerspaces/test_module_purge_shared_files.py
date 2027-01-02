"""Two spaces can name one file (an older copy on the same server kept its keys). The purge of a module in one of them
leaves it to the other, in either order, and each space gets its bytes back only for what its own purge deleted."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.conf import settings
from django.utils import timezone

from apps.inventory import public_image_storage
from apps.makerspaces import module_purge_storage, purge_object_receipts, purge_object_references
from apps.makerspaces.models import Makerspace, MemberCard, TenantPurgeObjectReceipt
from apps.makerspaces.module_purge import purge_module
from apps.makerspaces.module_purge_plans import BY_KEY
from apps.shop.models import ShopProduct
from apps.tenant_migration.models import TenantImportJob, TenantImportObject
from tests.audit_mac_helpers import make_user
from tests.purge_store_helpers import StoreClient

pytestmark = pytest.mark.django_db
FACE, PICTURE = "member-cards/1/shared.png", "shop/1/shared.png"


@pytest.fixture
def deleted(monkeypatch):
    gone = []
    monkeypatch.setattr("apps.evidence.storage._client", lambda: None)
    monkeypatch.setattr(module_purge_storage, "delete_all_versions", lambda _client, *, bucket, key: gone.append(key))
    monkeypatch.setattr(public_image_storage, "object_size", lambda key: 30)
    monkeypatch.setattr(public_image_storage, "delete_object", lambda key: gone.append(key) or True)
    return gone


@pytest.fixture
def spaces():
    """The one that was copied and its copy; both were charged for the files."""
    made = []
    for number in (1, 2):
        space = Makerspace.objects.create(name=f"Copy {number}", slug=f"shared-{number}", storage_bytes_used=100)
        MemberCard.objects.create(makerspace=space, card_number=1, photo_object_key=FACE, photo_content_type="image/png",
                                  photo_size_bytes=40, photo_consent_at="2027-01-01T00:00Z", photo_consent_version="v1")
        ShopProduct.objects.create(makerspace=space, name="Tee", slug="tee", image_key=PICTURE)
        made.append(space)
    return made


def _purge(space):
    """What `purge_module` does with the files: list them, delete the rows, then the files."""
    private, sizes = [], BY_KEY["membership"].private_key_sizes(space)
    BY_KEY["membership"].private_keys(space, private.append)
    public = BY_KEY["shop"].public_image_keys(space)
    MemberCard.objects.filter(makerspace=space).delete()
    ShopProduct.objects.filter(makerspace=space).delete()
    module_purge_storage._free_private_storage(space, sizes, module_purge_storage._delete_private_keys(private))
    module_purge_storage._delete_public_images_and_free_storage(space, public)
    space.refresh_from_db()
    return space.storage_bytes_used


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_the_last_space_that_names_a_file_deletes_it(spaces, deleted, order):
    first, last = (spaces[place] for place in order)
    assert _purge(first) == 100 and deleted == []
    assert _purge(last) == 100 - 40 - 30
    assert sorted(deleted) == sorted([FACE, f"staging/{FACE}", PICTURE])
    first.refresh_from_db()
    assert first.storage_bytes_used == 100  # not its delete; a recount of the space corrects the figure


def _import_list(space, status, state="verified"):
    """The list of its files that the import of a space leaves behind."""
    job = TenantImportJob.objects.create(
        source_archive_digest="d" * 64, actor=make_user(f"mover-{space.pk}"), storage_mode="versioned", status=status,
        target_makerspace=space, expires_at=timezone.now() + timedelta(days=1))
    for kind, key in (("private", FACE), ("public_image", PICTURE)):
        TenantImportObject.objects.create(job=job, bucket_kind=kind, source_key=key, staging_key=f"import/{key}",
                                          target_key=key, size=1, sha256="a" * 64, state=state)


@pytest.mark.parametrize("whose", [0, 1])
@pytest.mark.parametrize("status,state,goes", [
    ("completed", "verified", True), ("failed", "rolled_back", True), ("finalizing", "verified", False)])
def test_only_an_import_that_still_runs_holds_files_by_its_list(spaces, deleted, whose, status, state, goes):
    for model in (MemberCard, ShopProduct):
        model.objects.filter(makerspace=spaces[1]).delete()
    _import_list(spaces[whose], status, state)
    assert _purge(spaces[0]) == (100 - 40 - 30 if goes else 100)
    assert sorted(deleted) == (sorted([FACE, f"staging/{FACE}", PICTURE]) if goes else [])


def _due():
    return set(TenantPurgeObjectReceipt.objects.filter(next_reconcile_at__lt=purge_object_receipts.DONE).values_list(
        "bucket", "object_key"))


def test_the_clean_up_finishes_a_purge_that_was_cut_off(spaces, deleted, monkeypatch):
    """The web server ends a request that takes too long; whatever was not deleted by then has a receipt."""
    gone = _cut_off_after_the_rows(spaces[1])
    assert _due() == gone and deleted == []
    monkeypatch.setattr(purge_object_receipts.storage, "_client", StoreClient)
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions", lambda _client, *, bucket, key: (
        deleted.append(key), SimpleNamespace(absence_confirmed=True))[1])
    later = timezone.now() + timedelta(hours=1)
    purge_object_receipts.reconcile_purge_objects(now=later)
    assert deleted == [] and _due() == gone  # the other space still names them
    MemberCard.objects.filter(makerspace=spaces[0]).delete()
    ShopProduct.objects.filter(makerspace=spaces[0]).delete()
    purge_object_receipts.reconcile_purge_objects(now=later + timedelta(hours=7))
    assert sorted(deleted) == sorted(key for _bucket, key in gone) and _due() == set()


def _cut_off_after_the_rows(space):
    private = []
    BY_KEY["membership"].private_keys(space, private.append)
    module_purge_storage._record_file_receipts([*private, "adapter-artifacts/1/a"], [PICTURE])
    MemberCard.objects.filter(makerspace=space).delete()
    ShopProduct.objects.filter(makerspace=space).delete()
    return {(settings.AWS_STORAGE_BUCKET_NAME, key) for key in private} | {(settings.PUBLIC_IMAGE_BUCKET, PICTURE)}


@pytest.mark.parametrize("module,key", [("membership", FACE), ("shop", PICTURE)])
def test_the_real_purge_leaves_the_receipts(spaces, module, key):
    """Needs PostgreSQL. What follows the commit does not run in this test, as after a cut-off."""
    from apps.accounts.models import User

    spaces[0].enabled_modules = [name for name in spaces[0].enabled_modules if name != module]
    spaces[0].save(update_fields=["enabled_modules"])
    purge_module(spaces[0], module, User.objects.create_superuser(username="cut-off", password=None))
    assert key in {name for _bucket, name in _due()}


def test_many_files_are_asked_about_together(spaces, deleted, monkeypatch):
    asked = []
    monkeypatch.setattr(purge_object_references, "held_objects", lambda files: asked.append(len(files)) or set())
    module_purge_storage._delete_private_keys([f"{number}.png" for number in range(101)])
    module_purge_storage._delete_public_images_and_free_storage(spaces[0], ["a.png", "b.png"])
    assert asked == [100, 1, 2] and len(deleted) == 103


def test_without_an_answer_nothing_is_deleted_or_given_back(spaces, deleted, monkeypatch):
    def unknown(*_args):
        raise purge_object_references.ObjectUseUnknown("hidden")

    monkeypatch.setattr(purge_object_references, "held_objects", unknown)
    assert _purge(spaces[0]) == 100 and deleted == []
