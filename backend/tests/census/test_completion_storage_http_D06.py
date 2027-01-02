"""Real return/document APIs refuse SDK faults without consuming stock or photos."""
import logging

import pytest
from django.apps import apps
from django.urls import reverse

from apps.evidence import storage as evidence_storage
from tests.census.adapters.d06_runtime import real_evidence_storage
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_artifact_storage_D06 import png_bytes
from tests.census.completion_faults_D06 import StorageFault
from tests.census.faults_census_D06 import FAULTS
from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
from tests.machines.route_support_cx11b_g2 import world
from tests.return_helpers import make_issued_request, return_payload

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_evidence_uploads,
              pytest.mark.area_lending, pytest.mark.area_machines]
REAL_FINALIZE = evidence_storage.finalize_upload


class StorageHttpContractFailure(AssertionError):
    pass


class StorageHttpDiagnosticFailure(AssertionError):
    pass


def _snapshot():
    labels = {"inventory", "hardware_requests", "boxes", "evidence", "audit", "makerspaces", "machines", "payments"}
    return {model._meta.label: list(model.objects.order_by("pk").values()) for model in apps.get_models()
            if model._meta.app_label in labels and model._meta.managed and not model._meta.proxy
            and model._meta.model_name != "evidenceuploadfinalization"}


def parameters():
    for family in ("evidence", "storage_client"):
        for fault in FAULTS:
            if family == "storage_client" and fault == "malformed":
                mark = pytest.mark.xfail(strict=True, raises=StorageHttpContractFailure, reason=
                    "CENSUS-D06-6: machines.storage.object_size leaks botocore parser errors through document finalization")
            else:
                mark = ()  # D06-20 fixed; return transport cases remain unpinned.
            yield pytest.param(family, fault, id=f"{family}-{fault}", marks=mark)


@pytest.mark.parametrize("family,fault", list(parameters()))
def test_storage_http_failure_keeps_all_domain_rows(family, fault, monkeypatch, settings, caplog, real_evidence_storage):
    if family == "evidence":
        space, client, actor, product, _issue, photo = handout_world(False, monkeypatch)
        from apps.evidence.models import EvidenceUploadFinalization
        EvidenceUploadFinalization.objects.get_or_create(evidence=photo)
        loan = make_issued_request(space, actor, [(product, 2)])
        body = return_payload(loan, photo)
        url = reverse("hardware_requests:request-return", args=[loan.pk])
        monkeypatch.setattr(evidence_storage, "finalize_upload", REAL_FINALIZE)
        # HTTP rollback must exercise finalization restored AFTER fixture setup.
        from tests.census.adapters.d06_runtime import REAL_EVIDENCE
        for name, function in REAL_EVIDENCE.items():
            monkeypatch.setattr(evidence_storage, name, function)
        site = next(site for site in sites_for("evidence") if site.callee.endswith("head_object"))
        injected = StorageFault(site, fault, png_bytes())
        monkeypatch.setattr(evidence_storage, "_client", lambda: injected.sdk)
        code = "evidence_storage_unavailable"
    else:
        from apps.machines import storage
        context = world(False)
        space, client = context.space, context.client
        key = storage.machine_object_key(space.pk, "pdf")
        body = {"object_key": key, "doc_type": "manual", "original_filename": "census.pdf"}
        url = reverse("admin-machine-documents", args=[context.machine.pk])
        site = next(site for site in sites_for("storage_client")
                    if site.path == "apps/machines/storage.py" and site.owner == "object_size")
        injected = StorageFault(site, fault)
        monkeypatch.setattr(storage, "_client", lambda: injected.sdk)
        code = "storage_unavailable"
    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.SPACEWORKS_DEPLOYMENT_PROFILE = "host", "full"
    settings.STORAGE_CAPABILITIES_FILE = ""
    before = _snapshot()
    caplog.set_level(logging.WARNING)
    response, error = None, None
    try:
        response = client.post(url, body, format="json")
    except Exception as exc:
        error = exc
    injected.reached()
    if error is not None:
        raise StorageHttpContractFailure(f"HTTP caller leaked {type(error).__name__}")
    assert (response.status_code, response.data["code"]) == (503, code)
    assert _snapshot() == before
    assert (injected.sdk.put_object.call_count, injected.sdk.copy_object.call_count) == (0, 0)
    if family == "evidence":
        from apps.evidence.models import EvidenceUploadFinalization
        state = EvidenceUploadFinalization.objects.get(evidence=photo)
        assert (state.status, state.claim_token, state.quota_charged) == ("pending", None, False)
    logs = [r for r in caplog.records if r.name.startswith("apps.")
            and r.__dict__.get("error_code") == code]
    if len(logs) != 1:
        raise StorageHttpDiagnosticFailure(f"Expected one structured {code} diagnostic")
