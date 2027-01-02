"""A moved space is counted, limited and given its bytes back while it is still importing.

Every import with a file failed from 8ab4d9f5c (18 Dec 2026) on: the counter asked for ordinary write admission,
which an importing space never gets. No test noticed, because each used an open space or replaced the counter.
"""
import ast
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.makerspaces import limits
from apps.makerspaces.models import Makerspace
from apps.tenant_migration import import_retry, object_promotion, object_storage
from apps.tenant_migration.insertion_errors import ImportVerificationError
from apps.tenant_migration.models import TenantImportJob, TenantImportObject
from apps.tenant_migration.object_import import rollback_import_objects
from apps.tenant_migration.object_promotion import promote_import_objects
from apps.tenant_migration.tenant_restore_objects import _charge_accepted_bytes
from tests.tenant_migration.object_helpers import memory_objects  # noqa: F401
from tests.tenant_migration.protocol_helpers import superadmin

pytestmark = pytest.mark.django_db(transaction=True)
State = TenantImportObject.State
FILES = {"first": b"0123456789", "second": b"01234567890123456789"}


def _import(name, store, *, state="importing", limit=None):
    space = Makerspace.objects.create(name=name, slug=name, lifecycle_state=state,
                                      resource_limit_overrides={"storage": limit} if limit else {})
    job = TenantImportJob.objects.create(source_archive_digest="c" * 64, target_makerspace=space, status="failed",
                                         actor=superadmin(f"{name}-actor"), expires_at=timezone.now() + timedelta(days=1))
    for key, data in FILES.items():
        TenantImportObject.objects.create(job=job, bucket_kind="private", source_key=key, staging_key=f"staged/{key}",
                                          target_key=f"target/{key}", size=len(data), sha256=sha256(data).hexdigest())
    _stage(store)
    return job


def _stage(store):
    for key, data in FILES.items():
        store["private"][f"staged/{key}"] = data
        store["content_types"]["private"][f"staged/{key}"] = "image/jpeg"


def _used(job):
    return Makerspace.objects.get(pk=job.target_makerspace_id).storage_bytes_used


def _states(job):
    return list(job.import_objects.order_by("pk").values_list("state", flat=True))


def test_the_files_of_an_import_are_counted_on_its_importing_target(memory_objects):  # noqa: F811
    job = _import("count-importing", memory_objects)
    with pytest.raises(NotFound):
        limits.add_storage(job.target_makerspace, 1)  # an ordinary upload stays refused

    assert promote_import_objects(job) == 2
    assert (_used(job), _states(job)) == (30, [State.VERIFIED, State.VERIFIED])
    assert promote_import_objects(job) == 0 and _used(job) == 30  # a second run counts nothing twice


def test_the_limit_of_the_target_applies_and_the_counted_bytes_come_back(memory_objects, settings):  # noqa: F811
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.test"
    job = _import("count-over-limit", memory_objects, limit=25)
    with pytest.raises(ValidationError) as refused:
        promote_import_objects(job)
    assert refused.value.detail["code"] == "limit_reached"
    assert (_used(job), _states(job)) == (10, [State.VERIFIED, State.FAILED])

    assert rollback_import_objects(job) == 2
    assert _used(job) == 0 and not memory_objects["private"]


def test_a_file_that_fails_after_it_was_counted_gives_its_bytes_back_and_the_retry_counts_once(
        memory_objects, monkeypatch):  # noqa: F811
    job = _import("count-retry", memory_objects)
    real = object_storage.digest_object
    with monkeypatch.context() as patch:
        patch.setattr(object_storage, "digest_object",
                      lambda kind, key: (1, "0" * 64) if key == "target/second" else real(kind, key))
        with pytest.raises(ImportVerificationError, match="checksum mismatch"):
            promote_import_objects(job)
    assert (_used(job), _states(job)) == (10, [State.VERIFIED, State.FAILED])
    rollback_import_objects(job)
    assert rollback_import_objects(job) == 0  # a second clean-up gives nothing back twice
    assert _used(job) == 0 and not memory_objects["private"]

    _stage(memory_objects)
    import_retry._requeue(job.actor, job)
    job.refresh_from_db()
    assert promote_import_objects(job) == 2
    assert _used(job) == 30


def test_an_aborted_import_gives_its_bytes_back(memory_objects):  # noqa: F811
    job = _import("count-aborted", memory_objects)
    promote_import_objects(job)
    Makerspace.objects.filter(pk=job.target_makerspace_id).update(lifecycle_state="aborted")
    assert rollback_import_objects(job) == 2
    assert _used(job) == 0


@pytest.mark.parametrize("state", ["active", "suspended", "aborted"])
def test_only_an_importing_target_is_counted_this_way(memory_objects, state):  # noqa: F811
    job = _import(f"count-{state}", memory_objects, state=state)
    with pytest.raises(ImportVerificationError, match="importing"):
        promote_import_objects(job)
    assert _used(job) == 0


def test_an_import_never_counts_on_the_target_of_another(memory_objects):  # noqa: F811
    job, other = _import("count-own", memory_objects), _import("count-other", memory_objects)
    row = job.import_objects.first()
    with pytest.raises(ImportVerificationError, match="another import"):
        object_promotion._mark_promoted_and_charge(row.pk, other.target_makerspace)
    assert (_used(job), _used(other)) == (0, 0)


def test_a_restored_dump_counts_its_files_on_the_importing_target(settings):
    settings.PLATFORM_DOMAIN_SUFFIX = ".space-works.test"
    space = Makerspace.objects.create(name="count-dump", slug="count-dump", lifecycle_state="importing",
                                      resource_limit_overrides={"storage": 50})

    def ledger(size):
        detail = {"key": "evidence/one.jpg", "bucket": settings.AWS_STORAGE_BUCKET_NAME, "digest": "a" * 64,
                  "accepted_size": size}
        return SimpleNamespace(records=lambda: [{"state": "begun", "phase": "object-load-0", "detail": detail}])

    for _run in range(2):  # a resumed run counts nothing twice
        _charge_accepted_bytes(ledger(40), space, "object-load-0")
        space.refresh_from_db()
        assert space.storage_bytes_used == 40
    with pytest.raises(ValidationError):
        _charge_accepted_bytes(ledger(60), space, "object-load-0")
    Makerspace.objects.filter(pk=space.pk).update(lifecycle_state="active")
    with pytest.raises(ImportVerificationError, match="importing"):
        _charge_accepted_bytes(ledger(45), space, "object-load-0")


STEPS = {"promote_import_objects", "_mark_promoted_and_charge", "_fence_failed_promotion", "rollback_import_objects"}


def test_import_tests_name_the_state_of_the_target_they_make():
    """A space is open unless a test says otherwise, and an open target proves nothing about an import."""
    unnamed = []
    for path in sorted(Path(__file__).parent.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
        if not any(ast.unparse(call.func).split(".")[-1] in STEPS for call in calls):
            continue
        unnamed += [f"{path.name}:{call.lineno}" for call in calls
                    if ast.unparse(call.func).endswith("Makerspace.objects.create")
                    and "lifecycle_state" not in {keyword.arg for keyword in call.keywords}]
    assert unnamed == []
