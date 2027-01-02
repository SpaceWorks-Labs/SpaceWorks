"""Signed Device Adapter API v1 routes, ``/api/v1/device/adapter/v1/...`` (decisions 310-312).

Authentication, replay protection, revocation and tenant gating are the existing signed device protocol; every
route is listed in ``route_registry_adapter`` (default-deny, ``devices.E001``). Adapter operations require
``machines.integrations`` and the applicable child switch. Routes preserve their validation order and use the
JSON Schemas published in ``docs/device-adapters/schemas``.
"""
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.response import Response

from apps.devices import services_adapter_access as access
from apps.devices import services_adapter_commands as commands
from apps.devices import services_adapter_hello as hello
from apps.devices import services_adapter_sessions as sessions
from apps.devices import services_adapter_status as status
from apps.devices.errors import DeviceErrorSerializer, DeviceReportErrorSerializer
from apps.devices.openapi_adapter import REQUESTS, RESPONSES
from apps.devices.views_adapter_base import SignedAdapterView, SignedCredentialView, check_optional_body
from apps.devices.views_printer_common import REPORT_ERRORS

TAG = "Device adapter API"
ERRORS = {code: OpenApiResponse(
    DeviceReportErrorSerializer if code == 409 else DeviceErrorSerializer, description=text,
) for code, text in (
    (400, "invalid_payload (the body does not match the published JSON Schema) or a typed adapter code."),
    (401, "Authentication, signature, timestamp or replay refused."),
    (403, "Device revoked, key rotated, or tenant unavailable."),
    (404, "The `machines.integrations` switch (or the capability's child switch) is off, the device is not an "
          "adapter, or the target is not this adapter's own binding."),
    (409, "A typed conflict (operation_conflict for changed event, usage, artifact, or command replay, "
          "lease_mismatch, unsupported_target, session_closed, job_not_acknowledged...); "
          "see docs/device-adapters/errors.md."),
    (410, "The lease expired (lease_expired) or the artifact is gone (artifact_expired)."),
    (413, "artifact_too_large, frame_too_large."), (423, "Tenant frozen for migration."),
    (429, "rate_limited (detections; slow down)."), (503, "storage_unavailable: object storage is down; retry."))}


def _doc(summary, request=None, response=None, code=200, *, conflict=None, description=None):
    """``request``/``response`` are keys of ``openapi_adapter``; ``request=None`` is a deliberately bodyless write
    (listed in ``openapi_contract.registry_bodyless``)."""
    responses = {code: RESPONSES[response] if response else OpenApiTypes.OBJECT, **ERRORS}
    if conflict:
        responses[409] = OpenApiResponse(DeviceReportErrorSerializer, description=conflict)
    return extend_schema(tags=[TAG], summary=summary, description=description,
                         request=REQUESTS[request] if request else None, responses=responses)


def _report_doc(summary, request, response, *, conflict, invalid="", validation=DeviceReportErrorSerializer):
    return extend_schema(
        tags=[TAG], summary=summary, request=REQUESTS[request],
        responses={200: RESPONSES[response], **REPORT_ERRORS, 400: OpenApiResponse(
            validation, description=f"parse_error, invalid_payload. {invalid}".rstrip()),
            409: OpenApiResponse(DeviceReportErrorSerializer, description=conflict)},
    )


class AdapterHelloView(SignedAdapterView):
    gate_in_handler = True

    @_doc("Declare the adapter's kind and capabilities; returns its bindings (signed)", "hello", "hello")
    def post(self, request):
        return Response(hello.hello(request.user, request.data))


class AdapterBindingsView(SignedAdapterView):
    @_doc("List the targets this adapter serves, with their capabilities (signed)", response="bindings")
    def get(self, request):
        return Response({"bindings": hello.active_bindings(request.user)})


class AdapterStatusView(SignedAdapterView):
    gate_in_handler = True

    @_doc("Report the normalised status of bound targets (signed, idempotent, throttled)", "status", "status",
          description="An admitted batch refreshes liveness. Unknown or inaccessible bindings return "
                      "`unknown_binding` in the batch results.")
    def post(self, request):
        return Response(status.store_status(request.user, request.data))


class AdapterEventsView(SignedAdapterView):
    gate_in_handler = True

    @_doc("Append typed events, idempotent by operation_id (signed)", "events", "events")
    def post(self, request):
        return Response(status.ingest_events(request.user, request.data))


class AdapterCommandLeaseView(SignedAdapterView):
    @_doc("Lease the next queued command for this adapter (signed)", response="command_lease")
    def post(self, request):
        check_optional_body(request)
        return Response(commands.lease(request.user))


class AdapterCommandAckView(SignedAdapterView):
    gate_in_handler = True

    @_doc("Acknowledge a leased command with its outcome (signed)", "command_ack", "command_ack",
          conflict="lease_mismatch for a visible command or operation_conflict for a changed acknowledgement.")
    def post(self, request, pk):
        return Response(commands.acknowledge(request.user, pk, request.data))


class AdapterAccessAuthorizeView(SignedCredentialView):
    gate_in_handler = True

    @_doc("Decide whether a credential may use a machine or open a door (signed)", "access", "access")
    def post(self, request):
        return Response(access.authorize(request.user, request.data))


class AdapterSessionStartView(SignedCredentialView):
    gate_in_handler = True

    @_doc("Start a metered machine session through the machine-session service (signed)", "session_start",
          "access")
    def post(self, request):
        return Response(sessions.start(request.user, request.data))


class AdapterSessionStopView(SignedAdapterView):
    gate_in_handler = True

    @_report_doc("Stop an adapter session and replay its original acknowledgement (signed)", "session_stop",
                 "session_stop", conflict="session_closed, or operation_conflict for a changed stop retry.")
    def post(self, request, pk):
        return Response(sessions.stop(request.user, pk, request.data))


class AdapterUsageLogView(SignedAdapterView):
    gate_in_handler = True

    @_report_doc("Record immutable usage and identify duplicate operation IDs (signed)",
                 "usage", "usage", invalid="invalid_range.",
                 conflict="operation_conflict for changed usage under an existing operation_id.")
    def post(self, request):
        return Response(sessions.log_usage(request.user, request.data))
