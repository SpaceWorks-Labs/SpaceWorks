import hashlib
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.card_designs import segmentation
from apps.card_designs.image_adapter import provider
from apps.card_designs.models_image_adapter import PlatformImageAdapter


def test_model_fetch_keeps_the_existing_file_until_the_download_passes_checks(monkeypatch, tmp_path):
    target = tmp_path / "model.onnx"
    target.write_bytes(b"old model")
    new_model = b"new model"
    response = SimpleNamespace(content=new_model, raise_for_status=lambda: None)
    monkeypatch.setattr(segmentation, "model_path", lambda: target)
    monkeypatch.setattr(segmentation, "MAX_MODEL_BYTES", len(new_model) - 1)
    monkeypatch.setattr("httpx.get", lambda *args, **kwargs: response)
    with pytest.raises(RuntimeError, match="^card_photo_model_too_large$"):
        segmentation.fetch_model()
    assert target.read_bytes() == b"old model"
    monkeypatch.setattr(segmentation, "MAX_MODEL_BYTES", len(new_model))
    monkeypatch.setattr(segmentation, "MODEL_SHA256", hashlib.sha256(new_model).hexdigest())
    assert segmentation.fetch_model() == target
    assert target.read_bytes() == new_model
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.django_db
def test_health_check_cannot_stamp_credentials_rotated_mid_request(monkeypatch):
    from django.utils import timezone

    row = PlatformImageAdapter.objects.create(provider_url="https://old.example.test", secret="old test value",
                                               secret_fingerprint="old")

    def health(config):
        assert config.url == "https://old.example.test"
        PlatformImageAdapter.objects.filter(pk=row.pk).update(provider_url="https://new.example.test",
                                                                  secret="new test value", updated_at=timezone.now())

    monkeypatch.setattr(provider.client, "test_connection", health)
    audit = Mock()
    monkeypatch.setattr(provider, "_record", audit)
    assert provider.test(None, row, scope="platform")["ok"] is True
    row.refresh_from_db()
    assert row.provider_url == "https://new.example.test"
    assert row.last_test_at is None and row.last_test_ok is None
    assert audit.call_args.args[-1] == {"outcome": "ok", "current": False}
