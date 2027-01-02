"""Round 32 lane D shard 01 (decisions 627, 760, 1016): audit signing keys, anchor sinks and the verification task, real function bodies.

* ``ObjectStorageAnchorSink.publish`` / ``ObjectStorageRotationMixin.publish_rotation`` - an S3 double records the write: ``anchored_at`` is the call instant and the Object Lock
  ``ObjectLockRetainUntilDate`` is that instant plus the configured retention in ELAPSED days (7 x 24 h, never calendar days), at the three probe clocks around the scenario midnight
* ``rotations.prepare_rotation`` / ``signing.provision_signing_key`` (persisted) - the created key and the signed transition carry the call instant exactly; a replay (pending rotation,
  existing active key) returns the stored row and does not re-stamp it
* ``tasks_verification.run_audit_verification`` (no database) - the closed outcome map; the task reads no clock of its own
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import key


def _sink(patch):
    from django.conf import settings
    from tests.audit.test_anchor_publish_cx6 import ObjectStore
    from apps.audit.anchors_object_storage import ObjectStorageAnchorSink
    for name, value in (("AUDIT_ATTESTATION_S3_BUCKET", "r32d-anchors"), ("AUDIT_ATTESTATION_S3_PREFIX", "anchors"), ("AUDIT_ATTESTATION_RETENTION_DAYS", 7),
                        ("AUDIT_ATTESTATION_S3_OBJECT_LOCK_MODE", ""), ("STORAGE_CAPABILITIES_FILE", ""), ("SPACEWORKS_DEPLOYMENT_PROFILE", "full"),
                        ("SPACEWORKS_DEPLOYMENT_MODE", "host")):
        patch.setattr(settings, name, value, raising=False)
    store = ObjectStore()
    patch.setattr("apps.audit.anchors_object_storage.s3_client", lambda *args, **kwargs: store)
    return ObjectStorageAnchorSink(), store


def publish(case, patch):
    from tests.audit.test_anchor_publish_cx6 import anchor
    for index, at in enumerate(edges(case)):
        sink, store = _sink(patch)
        freeze(patch, at)
        result = sink.publish(anchor(seq=0))
        assert result["anchored_at"] == at.isoformat(), (case.name, at)
        write = store.puts[0]
        assert write["ObjectLockRetainUntilDate"] == at + timedelta(days=7) and write["IfNoneMatch"] == "*", (case.name, at)
        freeze(patch, at + timedelta(hours=1))
        assert sink.publish(anchor(seq=0)) == result and len(store.puts) == 1, (case.name, "replay never re-stamps")


def publish_rotation(case, patch):
    from apps.ed25519 import fingerprint_public_key, generate_keypair
    from tests.audit.test_anchor_publish_cx6 import anchor, rotation
    for at in edges(case):
        sink, store = _sink(patch)
        old, new = generate_keypair(), generate_keypair()
        freeze(patch, at - timedelta(days=1))
        sink.publish(anchor(fingerprint_public_key(old[1])))
        freeze(patch, at)
        envelope = rotation(old, new)
        published = sink.publish_rotation(envelope)
        assert published["anchored_at"] == at.isoformat(), (case.name, at)
        write = store.puts[-1]
        assert write["ObjectLockRetainUntilDate"] == at + timedelta(days=7) and write["IfNoneMatch"] == "*", (case.name, at)
        freeze(patch, at + timedelta(hours=1))
        count = len(store.puts)
        assert sink.publish_rotation(envelope) == published and len(store.puts) == count, (case.name, "replay never re-stamps")


def _audit_world(slug):
    from django.conf import settings
    from tests.audit_mac_helpers import make_space, make_user
    return make_space(slug), make_user(slug)


def prepare(case, patch):
    from django.conf import settings
    from uuid import uuid4
    from apps.audit.batches import activate_scope, batch_envelope, seal_scope
    from apps.audit.rotations import prepare_rotation, scope_head
    from apps.audit.services import record
    from tests.audit_batch_helpers import MemoryAnchorSink
    patch.setattr(settings, "AUDIT_ATTESTATION_DEPLOYMENT_ID", "r32d-rotation", raising=False)
    for at in edges(case):
        space, actor = _audit_world("r32d-" + uuid4().hex[:10])
        sink = MemoryAnchorSink()
        old_key = activate_scope(space.pk, sink)
        record(actor, "audit.r32d.old", makerspace=space)
        sink.publish(batch_envelope(seal_scope(space.pk, old_key)))
        seq, root = scope_head(space.pk)
        freeze(patch, at)
        rotation, created = prepare_rotation(space.pk, actor=actor, expected_fingerprint=old_key.fingerprint, expected_head_seq=seq, expected_head_root=root)
        assert created and rotation.created_at == at and rotation.new_key.created_at == at, (case.name, at)
        freeze(patch, at + timedelta(days=3))
        again, created_again = prepare_rotation(space.pk, actor=actor, expected_fingerprint=old_key.fingerprint, expected_head_seq=seq, expected_head_root=root)
        assert not created_again and again.pk == rotation.pk and again.created_at == at, (case.name, "a pending claim is resumed, not re-stamped")


def provision(case, patch):
    from uuid import uuid4
    from django.conf import settings
    from apps.audit.signing import provision_signing_key
    patch.setattr(settings, "AUDIT_ATTESTATION_DEPLOYMENT_ID", "r32d-provision", raising=False)
    for at in edges(case):
        space, _actor = _audit_world("r32d-" + uuid4().hex[:10])
        freeze(patch, at)
        row, created = provision_signing_key(space.pk)
        assert created and row.created_at == at and row.is_active and row.version == 1, (case.name, at)
        freeze(patch, at + timedelta(days=3))
        again, created_again = provision_signing_key(space.pk)
        assert not created_again and again.pk == row.pk and again.created_at == at, (case.name, "replay returns the stored key")


def verification_task(case, patch):
    from celery.exceptions import SoftTimeLimitExceeded
    from django.utils import timezone
    from apps.audit import tasks_verification as tasks
    from apps.audit.verification_execution import RetryAttempt
    clock, enqueued, failed = [], [], []
    patch.setattr(timezone, "now", lambda: clock.append(1) or case.now)
    patch.setattr(tasks, "fail_attempt", lambda run_id, code: failed.append((run_id, code)))
    patch.setattr("apps.audit.verification_runs._enqueue", lambda run_id, countdown=0: enqueued.append((run_id, countdown)))

    def outcome(effect=None, result=None):
        def execute(run_id):
            if effect is not None:
                raise effect
            return result
        patch.setattr(tasks, "execute_attempt", execute)
        return tasks.run_audit_verification.run(7)
    assert outcome(result=NS(state="succeeded")) == "succeeded" and outcome(result=None) == "skipped"
    assert outcome(RetryAttempt()) == "retrying" and enqueued == [(7, 30)]
    assert outcome(SoftTimeLimitExceeded()) == "timed_out" and outcome(RuntimeError("secret")) == "failed"
    assert failed == [(7, "soft_time_limit"), (7, "task_error")] and clock == [], case.name


_A = "audit.anchors_object_storage"
CASES = {
    key(_A, "ObjectStorageAnchorSink.publish"): publish,
    key("audit.anchors_object_rotation", "ObjectStorageRotationMixin.publish_rotation"): publish_rotation,
    key("audit.rotation_lifecycle", "prepare_rotation"): prepare,
    key("audit.signing", "provision_signing_key"): provision,
    key("audit.tasks_verification", "run_audit_verification"): verification_task,
}
DATABASE_CASES = {key("audit.rotation_lifecycle", "prepare_rotation"), key("audit.signing", "provision_signing_key")}
