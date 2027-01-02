"""Round 25 shard 02 (decisions 627, 760): ``AssetJob.run.ready`` through the REAL storage / validate / scan / promote pipeline on the test stack's MinIO.

A participant asset in state ``validating`` has a real PDF in the bucket at its verification key; ``run`` freezes nothing new, validates the bytes (real ``pypdf`` check), scans (policy ``none``), promotes to the final
key (real multipart copy + checksum) and then enters the ``ready`` closure under the frozen clock. Only the cross-lane boundary, the quota counters and the obligation refresh are doubles (the r23 world's).

* ``AssetJob.run.ready``  the owning usage window is inclusive at its end: ``usage.expires_at <= now`` refuses ``asset_expired`` (410) and rejects the asset at ``expired_at = now``; one tick earlier the asset becomes
  ``ready`` with ``scanned_at = ready_at = now`` and ``expires_at`` copied from the usage window
"""
import _socket
from contextlib import contextmanager
from unittest import mock
from io import BytesIO
from types import SimpleNamespace as NS

from tests.census.round11_r23_04_census_D04 import _job, _job_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

_A = "events.submissions.asset_jobs"


def _pdf():
    from pypdf import PdfWriter
    writer, out = PdfWriter(), BytesIO()
    writer.add_blank_page(72, 72)
    writer.write(out)
    return out.getvalue()


def ready(scenario, patch):
    from django.conf import settings
    from apps.events.submissions import asset_jobs
    from apps.events.submissions.errors import SubmissionError
    from apps.events.submissions.models_assets import HackathonParticipantAsset
    from apps.events.tasks_assets import retained_storage
    from apps.object_storage import delete_all_versions
    end, body, written = scenario.bounds[1], _pdf(), []
    storage = retained_storage()
    try:
        for at, expired in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
            _, event, asset, work = _job_world(scenario, patch, state="validating", last_activity_at=end - 2 * EDGE, lease_until=None)
            keys = {"staging_key": asset.staging_key, "verification_key": asset.verification_key, "object_key": asset.object_key}  # locators are immutable (trigger)
            HackathonParticipantAsset.objects.filter(pk=asset.pk).update(declared_bytes=len(body), effective_cap=1 << 20, extension="pdf", subtype="pdf")
            asset.refresh_from_db()
            with mock.patch("socket.getaddrinfo", lambda *args, **kwargs: _socket.getaddrinfo(*args, **kwargs)):
                storage.client.put_object(Bucket=storage.bucket, Key=keys["verification_key"], Body=body, ContentType="application/pdf")
            written.extend(keys.values())

            @contextmanager
            def locked(**kwargs):
                yield NS(event=NS(makerspace=event.makerspace), group_caps={})
            noop = lambda *args, **kwargs: None  # noqa: E731
            patch.setattr(asset_jobs, "boundary", lambda: NS(locked=locked, storage_pool_locked=noop, invalidate_participant_asset_locked=noop))
            patch.setattr(asset_jobs, "usage_locked", lambda ctx: NS(expires_at=end))
            patch.setattr(asset_jobs, "charge", noop)
            job = _job(event, asset, storage)
            freeze(patch, at)
            try:
                with mock.patch("socket.getaddrinfo", lambda *args, **kwargs: _socket.getaddrinfo(*args, **kwargs)):  # the census blocks DNS; MinIO is the stack's own service
                    got = job.run(scan_options={"backend": "none"})
                error = None
            except SubmissionError as exc:
                got, error = None, exc
            asset.refresh_from_db()
            if expired:
                assert error is not None and (error.code, error.status) == ("asset_expired", 410), (scenario.name, at, error, got)
                assert (asset.state, asset.expired_at) == ("rejected", at), (scenario.name, at, asset.state, asset.expired_at)
            else:
                assert error is None and got == {"asset_id": asset.pk, "state": "ready"}, (scenario.name, at, error, got)
                assert (asset.state, asset.scanned_at, asset.ready_at, asset.expires_at) == ("ready", at, at, end), (scenario.name, at)
                assert asset.actual_bytes == len(body) and asset.scan_status == "skipped", (scenario.name, at)
    finally:
        with mock.patch("socket.getaddrinfo", lambda *args, **kwargs: _socket.getaddrinfo(*args, **kwargs)):
            for stale in written:
                try:
                    delete_all_versions(storage.client, bucket=settings.AWS_STORAGE_BUCKET_NAME, key=stale)
                except Exception:  # best-effort cleanup of the throwaway objects
                    pass


CASES = {key(_A, "AssetJob.run.ready"): ready}
DATABASE_CASES = set(CASES)
