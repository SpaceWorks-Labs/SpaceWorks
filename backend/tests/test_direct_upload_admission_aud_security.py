"""aud-security P2-F29, P2-F30: writers that sign their own URL pass the same admission, and bind each part's size."""

import re
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from apps.events.staged_forms.storage import StageStorage
from apps.events.submissions.errors import SubmissionError
from apps.events.submissions.storage import EventAssetStorage
from apps.makerspaces.private_upload_transport import PrivateTransportError
from apps.payments.event_payouts.attachment_storage import FinanceStorage

MB = 1024 ** 2
ENDPOINT = "https://storage.example.test"


def _signer(endpoint=ENDPOINT):
    signer = mock.Mock(meta=SimpleNamespace(endpoint_url=endpoint, region_name="auto"))
    signer.generate_presigned_post.return_value = {"url": endpoint, "fields": {}}
    signer.generate_presigned_url.return_value = endpoint
    return signer


def _asset(size, part_size=0):
    return SimpleNamespace(declared_bytes=size, part_size=part_size, multipart_upload_id="u", staging_key="staging/x",
                           declared_mime="application/zip", upload_not_after=datetime.now(UTC) + timedelta(hours=1))


def _request():
    return SimpleNamespace(not_after=datetime.now(UTC) + timedelta(hours=1), staging=SimpleNamespace(key="staging/x"),
                           mime="application/pdf", size_bytes=10, generation=1)


def _issue(name, signer):
    if name == "staged":
        return StageStorage(mock.Mock(), signer, "private").initialize(_request())
    if name == "payout":
        return FinanceStorage(mock.Mock(), signer, "private").initialize(_request())
    store = EventAssetStorage(mock.Mock(), signer, "private")
    if name == "single":
        return store.initialize(_asset(MB), now=datetime.now(UTC))
    return store.sign_parts(_asset(40 * MB, 16 * MB), [1, 3])


def test_every_part_url_binds_its_exact_size():
    signer = _signer()
    _issue("parts", signer)
    signed = {call.kwargs["Params"]["PartNumber"]: call.kwargs["Params"]["ContentLength"]
              for call in signer.generate_presigned_url.call_args_list}
    assert signed == {1: 16 * MB, 3: 8 * MB}


@pytest.mark.parametrize("name", ["staged", "payout", "single", "parts"])
def test_managed_mode_registers_the_whole_lifetime_of_the_url(name, settings):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "managed"
    with mock.patch("apps.storage_capabilities.direct_uploads.capabilities_and_state", return_value=(None, None)), \
            mock.patch("apps.backup.managed.presigns.register_presign") as lease:
        _issue(name, _signer())
    assert lease.call_count == 1 and 890 <= lease.call_args.args[0] <= 900


@pytest.mark.parametrize("name", ["staged", "payout", "single", "parts"])
def test_a_capture_that_closed_issuance_stops_the_url(name, settings):
    settings.SPACEWORKS_DEPLOYMENT_MODE = "managed"
    signer = _signer()
    with mock.patch("apps.storage_capabilities.direct_uploads.capabilities_and_state", return_value=(None, None)), \
            mock.patch("apps.backup.managed.presigns.register_presign", side_effect=RuntimeError("closed")), \
            pytest.raises((PrivateTransportError, SubmissionError)):
        _issue(name, signer)
    assert not signer.generate_presigned_post.called and not signer.generate_presigned_url.called


@pytest.mark.parametrize("name", ["staged", "payout", "single", "parts"])
def test_a_public_r2_dev_host_is_never_signed(name):
    signer = _signer("https://pub-1.r2.dev")
    with pytest.raises((PrivateTransportError, SubmissionError)):
        _issue(name, signer)
    assert not signer.generate_presigned_post.called and not signer.generate_presigned_url.called


def test_the_free_profile_reserves_and_covers_the_bytes(settings):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "free"
    module = "apps.storage_capabilities.direct_uploads"
    with mock.patch(f"{module}.capabilities_and_state", return_value=(None, None)), \
            mock.patch(f"{module}.transaction.atomic", return_value=nullcontext()), \
            mock.patch(f"{module}._reserve", return_value="r1") as reserve, \
            mock.patch("apps.operations.cloud_quotas.storage.cover_upload_authorization") as cover:
        _issue("parts", _signer())
    assert reserve.call_args.kwargs["max_bytes"] == 40 * MB
    assert cover.call_args.args == ("r1",)


def test_no_other_module_signs_an_upload_url_by_itself():
    root = Path(__file__).resolve().parents[1] / "apps"
    signs = re.compile(r"generate_presigned_post\(|generate_presigned_url\(\s*['\"](?:put_object|upload_part)")
    found = {path.relative_to(root).as_posix() for path in root.rglob("*.py")
             if "migrations" not in path.parts and signs.search(path.read_text(encoding="utf-8"))}
    unadmitted = {name for name in found if "direct_upload" not in (root / name).read_text(encoding="utf-8")}
    # `presign_upload` itself, and the storage checks that upload a probe object and give nobody the URL.
    assert unadmitted == {f"storage_capabilities/{name}.py" for name in (
        "presigning", "delivery_probes", "upload_probes")}, unadmitted
