"""Round 14 shard 02 (decisions 760, 898): storage-journal workers and tenant sweeps - heavy stored-instant worlds on ``liveness``.

Object storage and the outbound workers are recorders; the database, locks, quota release and audit run for real. Windows are ELAPSED durations (decision 898):

* ``public_page_asset_cleanup.clean_object``  a cleanup journal is worked once ``due_at <= now`` (inclusive), the oracle is the worker's own ``True``
* ``storage_reservation_cleanup._cleanup_upload``  an upload reservation is released once ``expires_at <= now`` (inclusive)
* ``storage_reservation_cleanup.cleanup_artifact``  a released orphan receipt is re-swept once ``expires_at <= now`` (inclusive)
* ``devices.services_adapter_artifacts.purge_expired``  a ready artifact is purged once ``expires_at <= now`` (inclusive)
* ``managed_hosting.trials.sweep``  a hosted trial expires once ``trial_ends_at <= now`` (inclusive; a later one is only reminded)
"""
from types import SimpleNamespace as NS
from unittest import mock
from uuid import uuid4

from django.conf import settings

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r14_world_census_D04 import born
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import key

_ABSENT = NS(absence_confirmed=True)


def _nothing_left():
    return (mock.patch("apps.object_storage.delete_all_versions", return_value=_ABSENT),
            mock.patch("apps.evidence.storage._client", return_value=mock.MagicMock()))


def _object(tenant, value):
    return f"events/website/{tenant.space.pk}/1/" + uuid4().hex


_JOB = born("apps.makerspaces.models_page_cleanup.PublicPageObjectCleanup", "due_at", owner_kind="makerspace",
            owner_id=lambda tenant, value: tenant.space.pk, page_id=1, object_key=_object, size_bytes=1, storage_accounted=False)


def _clean_object(invoke, tenant, at, row):
    with mock.patch("apps.makerspaces.website_assets.delete_object", return_value=True):
        return {row.pk} if invoke(row.pk) is True else set()


def _reservation(**extra):
    return born("apps.makerspaces.models_storage_reservations.StorageQuotaReservation", "expires_at", kind="census", size_bytes=1,
                object_key=lambda tenant, value: "census/" + uuid4().hex, final_key=lambda tenant, value: "final/" + uuid4().hex,
                staging_key=lambda tenant, value: "staging/" + uuid4().hex, bucket="census", final_bucket="census",
                storage_endpoint=lambda tenant, value: settings.AWS_S3_ENDPOINT_URL or "", **extra)


def _released(invoke, tenant, at, row):
    absent, client = _nothing_left()
    with absent, client:
        return {row.pk} if invoke(row.pk, now=at) is True else set()


def _orphan(invoke, tenant, at, row):
    absent, client = _nothing_left()
    with absent, client:
        return {row.pk} if invoke(row, now=at) is True else set()


def _artifact(invoke, tenant, at, row):
    from apps.devices.models import AdapterArtifact
    with mock.patch("apps.devices.services_adapter_artifacts._delete_bytes", return_value=None):
        invoke(now=at, space_id=tenant.space.pk)
    return {row.pk} if AdapterArtifact.objects.get(pk=row.pk).status == "purged" else set()


_ARTIFACT = born("apps.devices.models_adapter_media.AdapterArtifact", "expires_at", kind="thumbnail", content_type="image/jpeg", size_bytes=1,
                 operation_id=lambda tenant, value: uuid4(), status="ready", object_key=lambda tenant, value: "artifact/" + uuid4().hex)


def _trial(tenant, value):
    from apps.managed_hosting.models import HostingPlan, SpacePlanAssignment
    from apps.managed_hosting.models_hosting_type import SpaceHostingType
    fill(SpaceHostingType, tenant.ctx, makerspace=tenant.space, hosting_type="hosted")
    return fill(SpacePlanAssignment, {**tenant.ctx, HostingPlan: fill(HostingPlan, tenant.ctx, name="Census " + uuid4().hex[:8])},
                makerspace=tenant.space, trial_ends_at=value)


def _trials(invoke, tenant, at, row):
    seen = []

    def expire(assignment, now):
        seen.append(assignment.pk)
        return True
    with mock.patch("apps.makerspaces.domain_verification.hosts_other_spaces", return_value=True), \
            mock.patch("apps.managed_hosting.trials.expire", side_effect=expire), \
            mock.patch("apps.managed_hosting.trials.remind", return_value=False):
        invoke(now=at)
    return [pk for pk in seen if pk == row.pk]


_P, _S, _D, _H = "makerspaces.public_page_asset_cleanup", "makerspaces.storage_reservation_cleanup", "devices.services_adapter_artifacts", "managed_hosting.trials"
CASES = {
    key(_P, "clean_object"): liveness(key(_P, "clean_object"), ((_JOB, "due_lte", ZERO),), _clean_object, scoped=False, per_probe=True),
    key(_S, "_cleanup_upload"): liveness(key(_S, "_cleanup_upload"), ((_reservation(), "due_lte", ZERO),), _released, scoped=False, per_probe=True),
    key(_S, "cleanup_artifact"): liveness(key(_S, "cleanup_artifact"), ((_reservation(released=True), "due_lte", ZERO),), _orphan,
                                          scoped=False, per_probe=True),
    key(_D, "purge_expired"): liveness(key(_D, "purge_expired"), ((_ARTIFACT, "due_lte", ZERO),), _artifact, scoped=False, per_probe=True),
    key(_H, "sweep"): liveness(key(_H, "sweep"), ((_trial, "due_lte", ZERO),), _trials, scoped=False),
}
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/makerspaces/storage_reservation_cleanup.py::_cleanup_upload",  # storage_reservation_uploads._claim_upload
)}
# The rule moved to a function of the same shape, so the old proof is run against it.
MOVED_CASES["apps/makerspaces/storage_reservation_cleanup.py::_cleanup_upload"] = liveness(key("makerspaces.storage_reservation_uploads", "cleanup_upload"), ((_reservation(), "due_lte", ZERO),), _released,
    scoped=False, per_probe=True)
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
