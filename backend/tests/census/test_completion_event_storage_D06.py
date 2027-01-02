"""Every explicitly registered event/finance SDK line receives four wire faults."""
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from tests.census.cases_census_D06 import sites_for
from tests.census.completion_event_storage_D06 import prepare
from tests.census.completion_faults_D06 import (
    StorageFault, exact_error, invoke_failure,
)
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.area_events, pytest.mark.area_payments, pytest.mark.area_member_accounts]


def parameters():
    for site in sites_for("event_storage_completion"):
        for fault in FAULTS:
            yield pytest.param(site, fault, id=f"{site.key}-{fault}")


@pytest.mark.parametrize("site,fault", list(parameters()))
def test_event_storage_failure_refuses_exact_site(site, fault, monkeypatch):
    injected = StorageFault(site, fault)
    call, expected, code, status = prepare(site, injected, monkeypatch)
    result, error = invoke_failure(call, injected)
    exact_error(error, expected, code=code, status=status)
    assert result is None
    # Every successfully opened prerequisite response is closed on refusal.
    assert all(body.closed for body in injected.bodies)


def test_completion_with_a_missing_part_is_refused_before_the_provider_joins_anything():
    from apps.events.submissions.errors import SubmissionError
    from apps.events.submissions.storage import EventAssetStorage
    sdk = Mock()
    sdk.list_parts.return_value = {"Parts": [{"PartNumber": 1, "ETag": "etag", "Size": 4}]}
    asset = NS(staging_key="staging/key", multipart_upload_id="upload", declared_bytes=8, part_size=4, effective_cap=1024)
    with pytest.raises(SubmissionError) as refused:
        EventAssetStorage(sdk, sdk, "private").complete(asset)
    assert (refused.value.status_code, refused.value.get_codes()["code"]) == (409, "missing_upload_parts")
    sdk.complete_multipart_upload.assert_not_called()
