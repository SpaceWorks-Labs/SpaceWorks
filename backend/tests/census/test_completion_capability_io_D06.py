"""Actual outer storage callers refuse failed deletion, promotion and usage reads."""
import logging
import time

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.operations.cloud_jobs.contracts import ChunkContext
from apps.operations.models import CloudObjectAccount
from tests.census.adapters.d06_runtime import real_evidence_storage
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_capability_io_D06 import prepare
from tests.census.completion_faults_D06 import CompletionContractFailure, StorageFault, exact_error, invoke_failure
from tests.census.completion_storage_contract_D06 import install
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform, pytest.mark.area_backup]


class SamplingAvailabilityDiagnosticFailure(AssertionError):
    pass


def parameters():
    for site in sites_for("capability_io_completion"):
        for fault in FAULTS:
            marks = ()
            yield pytest.param(site, fault, id=f"{site.key}-{fault}", marks=marks)


@pytest.mark.parametrize("site,fault", list(parameters()))
def test_capability_io_refuses_selected_site(site, fault, monkeypatch, settings, tmp_path, real_evidence_storage):
    injected = StorageFault(site, fault)
    call, expected, code, value = prepare(site, injected, monkeypatch, settings, tmp_path)
    result, error = invoke_failure(call, injected)
    if expected is None:
        assert (result, error) == (value, None)
    else:
        exact_error(error, expected, code=code)
        assert result is None
    assert all(body.closed for body in injected.bodies)


def sampling_parameters():
    for phase in ("objects", "multipart"):
        for fault in FAULTS:
            mark = ()
            yield pytest.param(phase, fault, id=f"{phase}-{fault}", marks=mark)


@pytest.mark.parametrize("phase,fault", list(sampling_parameters()))
def test_storage_sampler_preserves_known_usage_and_cursor(phase, fault, monkeypatch, settings, tmp_path, caplog):
    from apps.operations.cloud_quotas import sampling, storage_clients
    site = next(site for site in sites_for("capability_io_completion")
                if (site.owner == "_multipart" if phase == "multipart" else
                    site.owner == "usage_page" and site.callee.endswith("list_objects_v2")))
    injected = StorageFault(site, fault)
    contracts = install(tmp_path, settings, injected.sdk)
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "free"
    contract = contracts["private"]
    row = CloudObjectAccount.objects.create(identity=contract.identity.fingerprint, used=17, observed=9,
        sampled_at=timezone.now(), started_at=timezone.now(), generation=1,
        cursor={"configuration": contract.fingerprint, "phase": phase})
    before = CloudObjectAccount.objects.filter(pk=row.pk).values().get()
    audits = list(AuditLog.objects.order_by("pk").values())
    monkeypatch.setattr(storage_clients, "s3_client", lambda *a, **kw: injected.sdk)
    def fence():
        assert CloudObjectAccount.objects.get(pk=row.pk).generation == 1
    context = ChunkContext(time.monotonic() + 20, fence, {"role": 0}, None, 1)
    caplog.set_level(logging.WARNING)
    result, error = None, None
    try:
        result = sampling.sample_storage_chunk(context)
    except Exception as exc:
        error = exc
    injected.reached()
    if error is not None:
        # The parser problem is independently exposed by the selected client
        # parameter above, and remains a real worker failure here too.
        from botocore.exceptions import ClientError
        from botocore.parsers import ResponseParserError
        if type(error) in (ResponseParserError, ClientError):
            raise CompletionContractFailure(f"Storage sampler leaked {type(error).__name__}")
        raise AssertionError(f"Storage sampler leaked {type(error).__name__}")
    assert (result.complete, result.checkpoint, result.processed) == (False, {"role": 0}, 0)
    after = CloudObjectAccount.objects.filter(pk=row.pk).values().get()
    assert after == {**before, "reason": "storage_usage_unknown"}
    assert list(AuditLog.objects.order_by("pk").values()) == audits
    logs = [r for r in caplog.records if r.name == sampling.__name__
            and r.__dict__.get("error_code") == "storage_usage_unknown"]
    if len(logs) != 1:
        raise SamplingAvailabilityDiagnosticFailure("Expected one sanitized usage-sampling failure diagnostic")
