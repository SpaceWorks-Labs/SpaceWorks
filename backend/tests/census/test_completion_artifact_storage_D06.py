"""Storage faults preserve typed refusals, optional-resource fallbacks and bytes."""
import pytest

from tests.census.adapters.d06_runtime import real_evidence_storage
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_artifact_storage_D06 import prepare
from tests.census.completion_faults_D06 import (
    CompletionContractFailure, StorageFault, assert_no_secret, exact_error, invoke_failure,
)
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.area_events, pytest.mark.area_evidence_uploads, pytest.mark.area_member_accounts,
              pytest.mark.area_membership, pytest.mark.area_tenant_migration, pytest.mark.area_reports]

# These sources catch BotoCoreError/ClientError but omit botocore's distinct
# ResponseParserError. Broad-exception optional-resource boundaries are excluded.
PARSER_DEFECT_PATHS = {
    "apps/events/certificate_artwork_storage.py", "apps/events/certificate_storage.py",
    "apps/events/profile_photos/snapshot.py", "apps/events/programme/cover_finalize.py",
}


def parameters():
    for site in sites_for("artifact_storage_completion"):
        for fault in FAULTS:
            marks = ()
            if (fault == "malformed" and site.path in PARSER_DEFECT_PATHS
                    and site.owner != "store_report_object"):
                marks = pytest.mark.xfail(strict=True, raises=CompletionContractFailure, reason=
                    "CENSUS-D06-17: selected artifact boundary leaks ResponseParserError instead of its typed refusal/fallback")
            yield pytest.param(site, fault, id=f"{site.key}-{fault}", marks=marks)


@pytest.mark.parametrize("site,fault", list(parameters()))
def test_artifact_storage_refuses_selected_site(
        site, fault, monkeypatch, settings, caplog, real_evidence_storage):
    injected = StorageFault(site, fault)
    call, expected, code, status, value = prepare(site, injected, monkeypatch, settings)
    result, error = invoke_failure(call, injected)
    if expected is not None:
        exact_error(error, expected, code=code, status=status)
        assert result is None
    else:
        if error is not None:
            raise CompletionContractFailure(f"Optional artifact leaked {type(error).__name__}")
        if value == "http_503":
            assert (result.status_code, result.content) == (503, b"Image storage is unavailable.")
        else:
            assert result == value
    assert all(body.closed for body in injected.bodies)
    assert_no_secret(caplog.records)
