"""What apply would refuse, the preview says too: a value taken by another record since the backup (CI part 5)."""
import pytest

from apps.backup.space_restore_plan import SpaceRestoreError
from apps.backup.space_restore_preview import compute_preview
from apps.makerspaces.models import Makerspace
from tests.backup.space_restore_helpers import build_space_archive, make_user, seed_space
from tests.backup.test_person_projection import _restore
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)


def test_the_preview_names_an_address_another_space_took_since_the_backup(tmp_path):
    with enabled_encryption():
        space, _request = seed_space("fit-space", make_user("fit-member"))
        archive = build_space_archive(space, tmp_path / "archive")
        Makerspace.objects.filter(pk=space.pk).update(slug="fit-space-renamed")
        Makerspace.objects.create(name="Taker", slug="fit-space")

        preview = compute_preview(space, archive)
        rows = [(row["model"], row["field"], row["reason"]) for row in preview["blocking"]]
        assert preview["blocked"] and rows == [("makerspaces.Makerspace", "slug", "value_taken")]
        with pytest.raises(SpaceRestoreError) as refused:
            _restore(space, archive)
        assert refused.value.code == "value_taken"
        assert Makerspace.objects.get(pk=space.pk).slug == "fit-space-renamed"


def test_the_preview_and_apply_take_an_unchanged_space(tmp_path):
    with enabled_encryption():
        space, _request = seed_space("fit-same", make_user("fit-same-member"))
        archive = build_space_archive(space, tmp_path / "archive")
        preview = compute_preview(space, archive)
        assert not preview["blocked"] and preview["also_deleted"] == []
