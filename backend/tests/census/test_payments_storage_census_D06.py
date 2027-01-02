"""Real provider/SDK failures reach typed boundaries, including malformed metadata."""
import logging
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError, ConnectTimeoutError, EndpointConnectionError

from apps.evidence import storage
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.payments.providers import razorpay
from apps.payments.providers.base import PaymentsUnavailable
from tests.census.cases_census_D06 import site_id, sites_for
from tests.census.faults_census_D06 import FAULTS, assert_sanitized, urllib_fault
from tests.census.adapters.d06_runtime import real_evidence_storage

pytestmark = [pytest.mark.area_payments, pytest.mark.area_evidence_uploads, pytest.mark.area_lending]


@pytest.mark.parametrize("site", sites_for("razorpay"), ids=site_id)
@pytest.mark.parametrize("fault", FAULTS)
def test_razorpay_fault_is_typed_and_logged(site, fault, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    send, reply = urllib_fault(monkeypatch, razorpay.urllib.request, fault)
    source = SimpleNamespace(secret_key="private", publishable_key="rzp_public")
    expected = {"http_503": razorpay.RazorpayRequestError,
                "malformed": razorpay.RazorpayUnreadableResponse}.get(fault, PaymentsUnavailable)
    with pytest.raises(expected) as caught:
        razorpay.RazorpayProvider()._request(source, "POST", "/orders", {"amount": 100})
    assert type(caught.value) is expected
    assert str(caught.value) == {
        "http_503": "Razorpay rejected the request.",
        "malformed": "Razorpay sent an unreadable response.",
    }.get(fault, "Razorpay could not be reached.")
    send.assert_called_once()
    assert send.call_args.kwargs["timeout"] == 15
    message = {"http_503": "razorpay_http_error", "malformed": "razorpay_unreadable_response"}.get(
        fault, "razorpay_unreachable")
    assert [(r.getMessage(), r.path) for r in caplog.records if r.name == razorpay.__name__] == [(message, "/orders")]
    if fault == "http_503":
        assert (caught.value.status, caught.value.code, caught.value.description) == (503, "", "")
    if fault == "malformed":
        assert reply.closed is True
    assert_sanitized(caplog.records)


class EvidenceContractFailure(AssertionError):
    """The SDK was reached but its response escaped the typed boundary."""


def _storage_params():
    for site in sites_for("evidence"):
        for fault in FAULTS:
            yield pytest.param(site, fault, id=f"{site.key}-{fault}")


@pytest.mark.parametrize("site,fault", list(_storage_params()))
def test_evidence_fault_maps_to_exact_503(site, fault, monkeypatch, settings, real_evidence_storage):
    settings.EVIDENCE_MAX_BYTES = 1024
    sdk = Mock()
    sdk.head_object.return_value = {"ContentLength": 1, "ETag": "snapshot"}
    method = site.callee.rsplit(".", 1)[-1]
    selected = getattr(sdk, method)
    if fault == "malformed":
        selected.return_value = {}
    elif fault == "timeout":
        selected.side_effect = ConnectTimeoutError(endpoint_url="https://provider.invalid")
    elif fault == "connection":
        selected.side_effect = EndpointConnectionError(endpoint_url="https://provider.invalid")
    else:
        selected.side_effect = ClientError({"Error": {"Code": "ServiceUnavailable"},
            "ResponseMetadata": {"HTTPStatusCode": 503}}, method)
    monkeypatch.setattr(storage, "_client", lambda: sdk)
    error = None
    try:
        storage.validate_evidence_object("evidence/1/issue/census")
    except Exception as exc:
        error = exc
    selected.assert_called_once()  # A shadowed function is a fixture error, never an xfail.
    if type(error) is not storage.StorageUnavailable:
        raise EvidenceContractFailure(f"Expected StorageUnavailable, got {type(error).__name__}")
    response = workflow_exception_handler(error, {})
    assert (response.status_code, response.data) == (503, {
        # A head that answers without a usable size has its own message; the status and code are the same.
        "detail": ("Evidence object size is invalid." if fault == "malformed" and method == "head_object"
                   else "Evidence storage is unavailable."),
        "code": "evidence_storage_unavailable"})
    selected.assert_called_once()
    assert sdk.put_object.call_count == 0
    assert sdk.copy_object.call_count == 0
    assert sdk.delete_object.call_count == 0
