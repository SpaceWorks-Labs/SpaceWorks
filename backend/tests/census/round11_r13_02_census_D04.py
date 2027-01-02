"""Round 13 shard 02 (decisions 832, 898): retry / lease sweeps - the claim query is proven by WHICH rows reach the worker.

Same probe clocks and tenant-per-check discipline as shard 01. A sweep selects due rows with ``<field> <= now`` and then hands each one to a worker that talks to
object storage; the worker is replaced by a recorder (patched in the sweep's module namespace) so the oracle is exactly the claim query:

* ``events.staged_forms.retention.sweep``  a ``StageFileCleanup`` needs ``next_attempt_at <= now`` AND ``not_before <= now`` AND (no lease OR ``lease_until <= now``)
* ``backup.offsite_push._due_ids``  a pending upload is due at ``next_attempt_at <= now`` (inclusive), an uploading one once ``claimed_until < now`` (strict)
* ``backup.offsite_reverify.reverify_offsite_copies``  a verified copy is re-read once ``verified_at <= now - 30 ELAPSED days`` (inclusive)
"""
from contextlib import contextmanager
from datetime import timedelta
from unittest import mock

from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)


@contextmanager
def _recorded(target, seen):
    def worker(pk, *args, **kwargs):
        seen.append(getattr(pk, "pk", pk))
        return True
    with mock.patch(target, side_effect=worker):
        yield


def _swept(target, invoke_kwargs=None):
    def call(invoke, tenant, at, row):
        seen = []
        with _recorded(target, seen):
            invoke(**(invoke_kwargs or {}))
        return [pk for pk in seen if pk == row.pk]
    return call


def _past(tenant, value):
    return value - DAY


_SF = "apps.events.staged_forms.upload_models.StageFileCleanup"
_CLEANUP = ((make(_SF, "next_attempt_at", not_before=_past), "due_lte", ZERO),
            (make(_SF, "not_before", next_attempt_at=_past), "due_lte", ZERO),
            (make(_SF, "lease_until", next_attempt_at=_past, not_before=_past), "due_lte", ZERO))
_UP = "apps.backup.models.BackupDestinationUpload"
_COMMON = {"scope_snapshot": "deployment", "integrity_source": "archive_row", "remote_locator": "census/object",
           "expected_size_bytes": 1, "expected_sha256": "0" * 64, "expires_at": lambda tenant, value: value + 400 * DAY}


def _upload(field, **extra):
    return make(_UP, field, archive_completed_at_snapshot=lambda tenant, value: value, **_COMMON, **extra)


class _Remote:
    """``offsite_client.destination_client`` / ``read_back`` stand-ins: the read-back succeeds."""


def _reverify(invoke, tenant, at, row):
    from apps.backup import offsite_client
    from apps.backup.models import BackupDestinationUpload
    before = row.verified_at
    with mock.patch.object(offsite_client, "destination_client", return_value=_Remote()), \
            mock.patch.object(offsite_client, "read_back", return_value=(row.expected_size_bytes, row.expected_sha256)):
        invoke(limit=50)
    return [row.pk] if BackupDestinationUpload.objects.get(pk=row.pk).verified_at != before else []


def _due_ids(invoke, tenant, at, row):
    return invoke(100)


_S, _P, _V = "events.staged_forms.retention", "backup.offsite_push", "backup.offsite_reverify"
CASES = {
    key(_S, "sweep"): liveness(key(_S, "sweep"), _CLEANUP, _swept("apps.events.staged_forms.retention.cleanup_one"),
                               scoped=False, per_probe=True),
    key(_P, "_due_ids"): liveness(key(_P, "_due_ids"), (
        (_upload("next_attempt_at", state="pending"), "due_lte", ZERO),
        (_upload("claimed_until", state="uploading", next_attempt_at=_past), "due_lt", ZERO)), _due_ids, scoped=False),
    key(_V, "reverify_offsite_copies"): liveness(key(_V, "reverify_offsite_copies"), (
        (_upload("verified_at", state="bytes_verified", verified_size_bytes=1), "due_lte", 30 * DAY),), _reverify, scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
