"""Backup storage boundaries fail without fabricating a capture, undo or remote copy."""
import pytest

from tests.census.cases_census_D06 import sites_for
from tests.census.completion_backup_io_D06 import prepare
from tests.census.completion_faults_D06 import CompletionContractFailure, StorageFault, exact_error, invoke_failure
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.django_db, pytest.mark.area_backup]
PARSER_DEFECTS = {"apps/backup/offsite_client.py", "apps/backup/storage_promotion.py", "apps/backup/offsite_push.py"}


def parameters():
    for site in sites_for("backup_io_completion"):
        for fault in FAULTS:
            marks = ()
            yield pytest.param(site, fault, id=f"{site.key}-{fault}", marks=marks)


@pytest.mark.parametrize("site,fault", list(parameters()))
def test_backup_io_failure_reaches_exact_call_and_preserves_ownership(site, fault, monkeypatch, settings, tmp_path, caplog):
    if site.owner == "_push_one":
        # This discovered GET is inside the worker itself. Exercise its real
        # claim/retry contract rather than inventing a second leaf adapter.
        from tests.census.test_completion_backup_flow_D06 import test_offsite_worker_preserves_source_and_retry_intent
        test_offsite_worker_preserves_source_and_retry_intent(fault, monkeypatch, settings, caplog)
        return
    injected = StorageFault(site, fault)
    call, expected, code, check = prepare(site, injected, monkeypatch, settings, tmp_path)
    result, error = invoke_failure(call, injected)
    exact_error(error, expected, code=code)
    assert result is None
    check()
    assert all(body.closed for body in injected.bodies)
