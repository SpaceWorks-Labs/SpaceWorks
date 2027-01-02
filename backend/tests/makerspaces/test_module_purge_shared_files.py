"""Two spaces can name one file (an older copy on the same server kept its keys). The purge of a module in one of them
leaves it to the other, in either order, and each space gets its bytes back only for what its own purge deleted."""
import pytest

from apps.inventory import public_image_storage
from apps.makerspaces import module_purge_storage, purge_object_references
from apps.makerspaces.models import Makerspace, MemberCard
from apps.makerspaces.module_purge_plans import BY_KEY
from apps.shop.models import ShopProduct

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


def test_without_an_answer_nothing_is_deleted_or_given_back(spaces, deleted, monkeypatch):
    def unknown(*_args):
        raise purge_object_references.ObjectUseUnknown("hidden")

    monkeypatch.setattr(purge_object_references, "held_objects", unknown)
    assert _purge(spaces[0]) == 100 and deleted == []
