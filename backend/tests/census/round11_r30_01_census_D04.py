"""Round 30 shard 01 (decisions 627, 760, 1012): the two private upload signers, real function bodies with a recording S3 double (no database).

An upload may be started or signed only while ``upload_not_after - now`` is at least one WHOLE elapsed second (``int(total_seconds())``), and the signed lifetime is
``min(900, remaining)``. The deadline is the scenario's New York local midnight instant, so the spring/fall rows prove the rule on a 23 h / 25 h local day too.

* ``staged_forms.storage.StageStorage.initialize``   refuses ``asset_expired`` (410) below one second left; the presigned POST ``ExpiresIn`` is the remaining seconds, capped at 900
* ``submissions.storage.EventAssetStorage.initialize``  refuses ``uploads_closed`` (409) below one second; single-part POST and multipart descriptors both stamp ``expires_at = now + ttl``
* ``submissions.storage.EventAssetStorage.sign_parts``   reads the real UTC clock inside the module (``datetime.now(UTC)``, frozen here); same one-second floor and 900 s cap
"""
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

import pytest

from tests.census.scenarios_census_D04 import EDGE, key

SECOND = timedelta(seconds=1)
CAP = timedelta(seconds=900)


def _clock(at):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return at.astimezone(tz) if tz else at.replace(tzinfo=None)
    return Frozen


class _Browser:
    def __init__(self):
        self.expires = []

    def generate_presigned_post(self, **kwargs):
        self.expires.append(kwargs["ExpiresIn"])
        return {"url": "https://s3.test/up", "fields": {"key": kwargs["Key"]}}

    def generate_presigned_url(self, name, Params, ExpiresIn, HttpMethod):
        self.expires.append(ExpiresIn)
        return f"https://s3.test/{Params['PartNumber']}"


class _Client:
    def create_multipart_upload(self, **kwargs):
        return {"UploadId": "upload-1"}


def _probes(scenario):
    """(now, accepted, expected ttl seconds): exactly 1 s left is accepted, one microsecond less is not; a far deadline caps at 900 s."""
    deadline = scenario.bounds[1]
    return deadline, (
        (deadline - SECOND, True, 1),
        (deadline - SECOND + EDGE, False, 0),
        (deadline, False, 0),
        (deadline + EDGE, False, 0),
        (deadline - CAP, True, 900),
        (deadline - CAP - SECOND, True, 900),
        (deadline - CAP + SECOND, True, 899),
    )


def stage_initialize(scenario, patch):
    from apps.events.staged_forms import storage
    from apps.makerspaces.private_upload_transport import PrivateTransportError
    deadline, rows = _probes(scenario)
    for now, accepted, ttl in rows:
        patch.setattr(storage, "datetime", _clock(now))
        browser = _Browser()
        admitted = []
        # fd9ce6d24: upload admission (quota, capability checks) wraps the signing; it must see the same lifetime.
        patch.setattr(storage, "direct_upload", lambda *a, **kw: admitted.append(kw["ttl"]) or nullcontext())
        request = NS(not_after=deadline, staging=NS(key="stage/k"), mime="image/png", size_bytes=10, generation=3)
        service = storage.StageStorage(_Client(), browser, "bucket")
        if accepted:
            descriptor = service.initialize(request)
            assert browser.expires == [ttl] and descriptor.expires_at == now + timedelta(seconds=ttl) <= deadline and descriptor.generation == 3, (scenario.name, now)
            assert admitted == [ttl], (scenario.name, now)
        else:
            with pytest.raises(PrivateTransportError) as caught:
                service.initialize(request)
            assert (caught.value.code, caught.value.status) == ("asset_expired", 410) and browser.expires == [], (scenario.name, now)


def _asset(deadline, *, size, part_size=0, upload_id=""):
    return NS(upload_not_after=deadline, declared_bytes=size, declared_mime="video/mp4", staging_key="staging/k",
              part_size=part_size, multipart_upload_id=upload_id)


def asset_initialize(scenario, patch):
    from apps.events.submissions.errors import SubmissionError
    from apps.events.submissions.storage import SINGLE_LIMIT, EventAssetStorage
    deadline, rows = _probes(scenario)
    for size in (SINGLE_LIMIT - 1, SINGLE_LIMIT):
        for now, accepted, ttl in rows:
            browser = _Browser()
            service = EventAssetStorage(_Client(), browser, "bucket")
            asset = _asset(deadline, size=size)
            if accepted:
                descriptor, upload_id, part = service.initialize(asset, now=now)
                assert descriptor["expires_at"] == (now + timedelta(seconds=ttl)).isoformat(), (scenario.name, now, size)
                single = size < SINGLE_LIMIT
                assert (descriptor["method"], upload_id != "", part > 0) == (("POST", False, False) if single else ("MULTIPART", True, True))
                assert browser.expires == ([ttl] if single else []), (scenario.name, now, size)
            else:
                with pytest.raises(SubmissionError) as caught:
                    service.initialize(asset, now=now)
                assert (caught.value.code, caught.value.status_code) == ("uploads_closed", 409) and browser.expires == [], (scenario.name, now, size)


def sign_parts(scenario, patch):
    from apps.events.submissions import storage
    from apps.events.submissions.errors import SubmissionError
    deadline, rows = _probes(scenario)
    for now, accepted, ttl in rows:
        patch.setattr(storage, "datetime", _clock(now))
        browser = _Browser()
        service = storage.EventAssetStorage(_Client(), browser, "bucket")
        asset = _asset(deadline, size=30 * 1024 ** 2, part_size=16 * 1024 ** 2, upload_id="upload-1")
        if accepted:
            signed = service.sign_parts(asset, [1, 2])
            assert [row["part_number"] for row in signed] == [1, 2] and browser.expires == [ttl, ttl], (scenario.name, now)
        else:
            with pytest.raises(SubmissionError) as caught:
                service.sign_parts(asset, [1])
            assert (caught.value.code, caught.value.status_code) == ("uploads_closed", 409) and browser.expires == [], (scenario.name, now)


CASES = {
    key("events.staged_forms.storage", "StageStorage.initialize"): stage_initialize,
    key("events.submissions.storage", "EventAssetStorage.initialize"): asset_initialize,
    key("events.submissions.storage", "EventAssetStorage.sign_parts"): sign_parts,
}
