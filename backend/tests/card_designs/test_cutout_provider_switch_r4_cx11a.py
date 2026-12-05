"""Switch changes during real worker attempts retain running jobs without late writes."""
from contextlib import ExitStack
from datetime import timedelta
from io import BytesIO

import pytest
from django.apps import apps
from django.test import TestCase
from django.utils import timezone

from apps.card_designs import cutouts
from apps.card_designs.image_adapter.errors import AdapterError
from apps.card_designs.models_cutout import CardPhotoCutout
from apps.evidence import storage
from tests.card_designs.test_cutout_timeout_recovery_cx11a import SWITCHES, job_for
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot
from tests.parity_0120.bg_eraser.conftest import png

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_events]


def storage_and_provider(monkeypatch):
    image, uploads = png(), []

    class Store:
        def get_object(self, **kwargs):
            return {"Body": BytesIO(image)}

        def put_object(self, **kwargs):
            uploads.append((kwargs["Key"], kwargs["Body"], kwargs["ContentType"]))

    monkeypatch.setattr(storage, "_client", lambda: Store())
    provider = apps.get_model("card_designs", "PlatformImageAdapter")()
    provider.provider_url = "https://eraser.example.org"
    provider.set_secret("provider-switch-local-secret")
    provider.save()
    return image, uploads


@pytest.mark.parametrize("kind,key", SWITCHES)
@pytest.mark.parametrize("outcome", ["success", "retryable", "terminal"])
def test_provider_return_checks_live_switch_before_retry_failure_or_storage(kind, key, outcome, monkeypatch):
    space = live_space("cutout-provider-switch", MODULE_KEYS)
    job = job_for(space, kind)
    image, uploads = storage_and_provider(monkeypatch)
    calls, kept = [], {}
    with ExitStack() as fence:
        def remove(config, data, mime):
            calls.append((config.scope, data, mime))
            kept["row"] = CardPhotoCutout.objects.values().get(pk=job.pk)
            assert (kept["row"]["state"], kept["row"]["attempts"]) == ("running", 1)
            kept["switch"] = disable(space, key)
            kept["space"] = type(space).objects.values().get(pk=space.pk)
            kept["domain"] = domain_snapshot()
            fence.enter_context(no_writes())  # installed only AFTER the real claim and switch change
            if outcome != "success":
                raise AdapterError("provider_timeout" if outcome == "retryable" else "invalid_response",
                                   retryable=outcome == "retryable")
            return image, 40, 60

        monkeypatch.setattr(cutouts.client, "remove_background", remove)
        assert cutouts.run(job.pk) is None
        assert CardPhotoCutout.objects.values().get(pk=job.pk) == kept["row"]
        assert type(space).objects.values().get(pk=space.pk) == kept["space"]
        assert domain_snapshot() == kept["domain"]
        assert uploads == []
        assert calls == [("platform", image, "image/png")]
    restore(space, *kept["switch"])
    # Recover the SAME abandoned running row after restoration, through the real claim.
    CardPhotoCutout.objects.filter(pk=job.pk).update(
        updated_at=timezone.now() - timedelta(seconds=cutouts.STALE_AFTER_SECONDS + 1))
    monkeypatch.setattr(cutouts.client, "remove_background", lambda *args: (image, 40, 60))
    assert cutouts.run(job.pk) is None
    job.refresh_from_db()
    assert (job.state, job.attempts, job.error_code, job.width, job.height) == ("done", 2, "", 40, 60)
    assert uploads == [(job.cutout_key, image, "image/png")]
    assert list(apps.get_model("audit", "AuditLog").objects.filter(
        action__startswith="card.photo_cutout_").values_list("action", "target_id")) == [
            ("card.photo_cutout_done", str(job.pk))]


@pytest.mark.parametrize("kind,key", SWITCHES)
def test_final_locked_completion_rechecks_switch_after_upload(kind, key, monkeypatch):
    space = live_space("cutout-final-switch", MODULE_KEYS)
    job = job_for(space, kind)
    image, uploads = storage_and_provider(monkeypatch)
    initial_storage = type(space).objects.values_list("storage_bytes_used", flat=True).get(pk=space.pk)
    monkeypatch.setattr(cutouts.client, "remove_background", lambda *args: (image, 40, 60))
    real_put, kept, deleted = cutouts.put_bytes, {}, []

    def put(*args):
        result = real_put(*args)
        kept["switch"] = disable(space, key)
        kept["row"] = CardPhotoCutout.objects.values().get(pk=job.pk)
        return result

    monkeypatch.setattr(cutouts, "put_bytes", put)
    monkeypatch.setattr(cutouts, "delete_quietly", deleted.append)
    with TestCase.captureOnCommitCallbacks(execute=True):
        assert cutouts.run(job.pk) is None
    assert CardPhotoCutout.objects.values().get(pk=job.pk) == kept["row"]
    assert len(uploads) == 1
    assert deleted == [uploads[0][0]]
    assert apps.get_model("audit", "AuditLog").objects.filter(action="card.photo_cutout_done").count() == 0
    assert type(space).objects.values_list("storage_bytes_used", flat=True).get(pk=space.pk) == initial_storage
    restore(space, *kept["switch"])
    monkeypatch.setattr(cutouts, "put_bytes", real_put)
    CardPhotoCutout.objects.filter(pk=job.pk).update(
        updated_at=timezone.now() - timedelta(seconds=cutouts.STALE_AFTER_SECONDS + 1))
    assert cutouts.run(job.pk) is None
    job.refresh_from_db()
    assert (job.state, job.attempts, job.width, job.height) == ("done", 2, 40, 60)
    assert type(space).objects.values_list("storage_bytes_used", flat=True).get(pk=space.pk) == initial_storage + len(image)
    assert apps.get_model("audit", "AuditLog").objects.filter(action="card.photo_cutout_done").count() == 1
