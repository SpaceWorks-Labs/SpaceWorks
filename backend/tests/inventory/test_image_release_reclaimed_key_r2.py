"""line-operations-02-r2 F4: a release queued at commit never deletes a key another row claimed meanwhile."""
from unittest.mock import patch

import pytest

from apps.inventory import public_image_storage
from apps.makerspaces.models import Makerspace
from tests.return_helpers import make_product, make_space

pytestmark = pytest.mark.django_db

KEY = "products/r2-reclaimed.png"


def test_release_skips_a_key_claimed_after_the_detach(django_capture_on_commit_callbacks):
    space = make_space("image-release-reclaimed")
    Makerspace.objects.filter(pk=space.pk).update(storage_bytes_used=500)
    first = make_product(space, name="First", image_key=KEY)
    second = make_product(space, name="Second")
    with patch.object(public_image_storage, "object_size", return_value=100), \
            patch.object(public_image_storage, "delete_object", return_value=True) as delete:
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            first.image_key = ""
            first.save(update_fields=["image_key"])
            public_image_storage.release_public_image_on_commit(space, KEY)
        second.image_key = KEY
        second.save(update_fields=["image_key"])
        for callback in callbacks:
            callback()
    delete.assert_not_called()
    assert Makerspace.objects.get(pk=space.pk).storage_bytes_used == 500


def test_release_still_deletes_an_unreferenced_key(django_capture_on_commit_callbacks):
    space = make_space("image-release-unreferenced")
    Makerspace.objects.filter(pk=space.pk).update(storage_bytes_used=500)
    first = make_product(space, name="Only", image_key=KEY)
    with patch.object(public_image_storage, "object_size", return_value=100), \
            patch.object(public_image_storage, "delete_object", return_value=True) as delete:
        with django_capture_on_commit_callbacks(execute=True):
            first.image_key = ""
            first.save(update_fields=["image_key"])
            public_image_storage.release_public_image_on_commit(space, KEY)
    delete.assert_called_once_with(KEY)
    assert Makerspace.objects.get(pk=space.pk).storage_bytes_used == 400
