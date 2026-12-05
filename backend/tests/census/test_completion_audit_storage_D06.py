"""Actual immutable anchor sinks, cross-signed transitions and the real scheduler."""
import pytest

from apps.audit.anchors_base import AnchorTransportError
from apps.audit.anchors_object_storage import ObjectStorageAnchorSink
from tests.audit.test_anchor_publish_cx6 import ObjectStore, anchor, rotation, stored
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import CompletionContractFailure, StorageFault, exact_error, invoke_failure
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.area_audit, pytest.mark.area_platform]
OWNERS = {
    "apps/audit/anchors_object_io.py": ("iter_object_keys", "read_json_object"),
    "apps/audit/anchors_object_storage.py": ("ObjectStorageAnchorSink.publish",),
    "apps/audit/anchors_object_rotation.py": ("ObjectStorageRotationMixin.publish_rotation",),
}


def configure(injected, monkeypatch, settings):
    from apps.audit import anchors_object_storage
    settings.AUDIT_ATTESTATION_ANCHOR_BACKEND = "object_storage"
    settings.AUDIT_ATTESTATION_S3_BUCKET = "census-anchors"
    settings.AUDIT_ATTESTATION_RETENTION_DAYS = 1
    settings.AUDIT_ATTESTATION_S3_OBJECT_LOCK_MODE = "COMPLIANCE"
    settings.AUDIT_ATTESTATION_DEPLOYMENT_ID = "census-d06"
    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.SPACEWORKS_DEPLOYMENT_PROFILE = "host", "full"
    settings.STORAGE_CAPABILITIES_FILE = ""
    remote = ObjectStore()
    for method in ("get_object", "put_object", "list_objects_v2"):
        injected.overrides[method] = getattr(remote, method)
    monkeypatch.setattr(anchors_object_storage, "s3_client", lambda *a, **kw: injected.sdk)
    return ObjectStorageAnchorSink(), remote


def parameters():
    for site in sites_for("audit_storage_completion"):
        for fault in FAULTS:
            marks = ()
            yield pytest.param(site, fault, id=f"{site.key}-{fault}", marks=marks)


@pytest.mark.parametrize("site,fault", list(parameters()))
def test_audit_object_sink_refuses_selected_site(site, fault, monkeypatch, settings):
    from apps.audit import anchors_object_io
    from apps.ed25519 import fingerprint_public_key, generate_keypair
    injected = StorageFault(site, fault)
    sink, remote = configure(injected, monkeypatch, settings)
    if site.owner == "iter_object_keys":
        call = lambda: list(anchors_object_io.iter_object_keys(injected.sdk, "census-anchors", "prefix/", None, "Unavailable"))
    elif site.owner == "read_json_object":
        call = lambda: sink.fetch(("cx6-deployment", "makerspace:1", "a" * 64, 0))
    elif site.owner.endswith("publish_rotation"):
        old, new = generate_keypair(), generate_keypair()
        signer = fingerprint_public_key(old[1])
        envelope = anchor(signer=signer)
        remote.objects[sink._key(("cx6-deployment", "makerspace:1", signer, 0))] = stored(envelope)
        call = lambda: sink.publish_rotation(rotation(old, new))
    else:
        call = lambda: sink.publish(anchor())
    result, error = invoke_failure(call, injected)
    exact_error(error, AnchorTransportError)
    assert result is None
    assert remote.puts == []


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("fault", FAULTS)
def test_audit_scheduler_never_activates_unpublished_keys(fault, monkeypatch, settings, caplog):
    from apps.audit import batch_scheduler
    from apps.audit.models import AuditBatch, AuditBatchLeaf, AuditLog, AuditMacKey, AuditSigningKey
    from tests.census.adapters.serializer_factory_D06 import World
    world = World.seed()
    site = next(site for site in sites_for("audit_storage_completion") if site.owner == "ObjectStorageAnchorSink.publish")
    injected = StorageFault(site, fault)
    sink, remote = configure(injected, monkeypatch, settings)
    scopes = list(AuditMacKey.objects.order_by("makerspace_id").values_list("makerspace_id", flat=True))
    assert world.space.pk in scopes
    before = {model._meta.label: list(model.objects.order_by("pk").values())
              for model in (AuditLog, AuditBatch, AuditBatchLeaf)}
    assert batch_scheduler.run_audit_attestation() == {"sealed": 0, "failed": len(scopes)}
    assert len(injected.hits) == len(scopes)
    assert {model._meta.label: list(model.objects.order_by("pk").values())
            for model in (AuditLog, AuditBatch, AuditBatchLeaf)} == before
    assert list(AuditSigningKey.objects.order_by("makerspace_id").values_list("activated_at", flat=True)) == [None] * len(scopes)
    assert remote.puts == []
    assert [r.__dict__.get("makerspace_id") for r in caplog.records
            if r.name == batch_scheduler.__name__ and r.getMessage() == "audit_attestation_scope_failed"] == scopes
