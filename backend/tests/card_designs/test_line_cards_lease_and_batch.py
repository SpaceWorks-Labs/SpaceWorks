from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.card_designs import job_outputs, job_runner, photo_batch
from apps.card_designs.models import CardPhotoBatchItem
from tests.card_designs.flow_cd_world import rich_world


def test_losing_lease_removes_only_its_unpublished_result(monkeypatch):
    winning = "card-jobs/1/2/result-winning"
    losing = "card-jobs/1/2/result-losing"
    job = SimpleNamespace(pk=2, params={})
    finish = Mock(return_value=False)
    delete = Mock()
    monkeypatch.setattr(job_runner, "_finish", finish)
    monkeypatch.setattr(job_outputs, "discard_part", delete)
    job_runner._publish_output(job, (losing, 50, "application/pdf"))
    delete.assert_called_once_with(losing)
    assert (winning,) not in [call.args for call in delete.call_args_list]


@pytest.mark.django_db
def test_photo_intake_allocates_after_an_interleaved_upload(monkeypatch):
    world = rich_world("audit-photo-interleave")
    holder = world.mc
    person = {"id": holder.pk, "name": "A", "email": "a@example.test", "number": "A001", "has_photo": False}
    monkeypatch.setattr(photo_batch.roster, "holders", lambda *args: [person])
    monkeypatch.setattr("apps.makerspaces.storage_reservations.reserve", Mock())
    monkeypatch.setattr("apps.makerspaces.storage_reservations.record_final_key", Mock())

    def competing_upload(*args):
        CardPhotoBatchItem.objects.create(batch=world.batch, position=1, filename="first.png", holder_id=holder.pk)

    monkeypatch.setattr(photo_batch, "put_bytes", competing_upload)
    image = BytesIO()
    Image.new("RGB", (2, 2)).save(image, "PNG")
    file = SimpleUploadedFile("A001.png", image.getvalue(), content_type="image/png")
    assert photo_batch.add_files(world.batch, world.space, None, [file], actor=world.sm) == 0
    assert list(world.batch.items.values_list("position", "decision", "error_code")) == [
        (1, "apply", ""), (2, "skip", "duplicate_file")
    ]
