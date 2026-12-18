"""Signed Device Adapter API v1 routes, part 2: job dispatch + files, kiosk checkout, media (signaling, frames,
recording). Same authentication, tenant gating and 404-when-off behaviour as ``views_adapter``; every one is in
``route_registry_adapter`` and delegates to a service (no rule lives in a view)."""
from sys import get_int_max_str_digits, int_info

from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.response import Response

from apps.devices import services_adapter_jobs as jobs
from apps.devices import services_adapter_kiosk as kiosk
from apps.devices import services_adapter_media as media
from apps.devices.adapter_access import KIOSK_SWITCH, VIDEO_SWITCH
from apps.devices.adapters.schema import obj, text
from apps.devices.errors import DeviceErrorSerializer, DeviceReportErrorSerializer
from apps.devices.openapi_adapter import REQUESTS, RESPONSES
from apps.devices.services_adapter_core import check_storable
from apps.devices.views_adapter import ERRORS, TAG, _doc, _report_doc
from apps.devices.views_adapter_base import SignedAdapterView, SignedCredentialView, check_optional_body
from apps.devices.views_printer_common import REPORT_VALIDATION

AFTER = OpenApiParameter("after", int, description="Return only signals above this sequence number.")
KIOSK_REPLAY = ("The single-use evidence_id is the operation key within the live kiosk session. "
                "Identical retries return the original 201 response.")
KIOSK_RETURN_REPLAY = ("The single-use evidence_id is the operation key within the live kiosk session. "
                       "Identical retries return the original 200 response.")
KIOSK_CONFLICT = "operation_conflict for changed intent under the same evidence_id, or a tool state conflict."


class AdapterJobLeaseView(SignedAdapterView):
    @_doc("Lease the next dispatched machine-service job (signed; held back until the area is clear)",
          response="job_lease")
    def post(self, request):
        check_optional_body(request)
        return Response(jobs.lease(request.user))


class AdapterJobAckView(SignedAdapterView):
    gate_in_handler = True

    @_doc("Acknowledge a leased job and bind the vendor external job id (signed, idempotent)", "job_ack", "job_ack")
    def post(self, request, pk):
        return Response(jobs.acknowledge(request.user, pk, request.data))


class AdapterJobProgressView(SignedAdapterView):
    gate_in_handler = True

    @_doc("Report progress of an acknowledged job (signed)", "job_progress", "job_progress")
    def post(self, request, pk):
        return Response(jobs.progress(request.user, pk, request.data))


class AdapterJobReportView(SignedAdapterView):
    gate_in_handler = True

    @_report_doc("Terminal report with measured consumption, idempotent by operation_id (signed)",
                 "job_report", "job_report",
                 invalid="Printer field or measurement validation, unknown_consumable_key, "
                         "consumable_recorder_not_allowed, or invalid_profile_consumption.",
                 conflict="printer_conflict, job_not_acknowledged, or consumable_already_recorded.",
                 validation=REPORT_VALIDATION.response)
    def post(self, request, pk):
        return Response(jobs.report(request.user, pk, request.data))


class AdapterJobFileView(SignedAdapterView):
    @_doc("Short-lived signed URLs for the job files (signed)", response="job_files")
    def get(self, request, pk):
        return Response(jobs.files(request.user, pk))


class SignedKioskView(SignedAdapterView):
    adapter_feature = KIOSK_SWITCH


class AdapterKioskStartView(SignedKioskView):
    gate_in_handler = True
    throttle_classes = SignedCredentialView.throttle_classes

    @_doc("Authenticate a member (card QR, NFC, PIN) and open a five-minute kiosk session (signed)", "kiosk_start",
          "kiosk_start", code=201)
    def post(self, request):
        return Response(kiosk.start(request.user, request.data), status=201)


class AdapterKioskSessionView(SignedKioskView):

    @_doc("End a kiosk session (signed)", response="kiosk_end")
    def delete(self, request, sid):
        return Response(kiosk.end(request.user, sid))


class AdapterKioskScanView(SignedKioskView):
    gate_in_handler = True

    @_doc("What may be done with a scanned tool: checkout, return or why not (signed)", "kiosk_scan", "kiosk_scan")
    def post(self, request, sid):
        return Response(kiosk.scan(request.user, sid, request.data))


class AdapterKioskEvidenceView(SignedKioskView):
    gate_in_handler = True

    @_doc("Presigned STAGING upload for the issue or return photo (signed)", "kiosk_evidence", "kiosk_evidence",
          code=201)
    def post(self, request, sid):
        return Response(kiosk.evidence(request.user, sid, request.data), status=201)


class AdapterKioskIssueView(SignedKioskView):
    gate_in_handler = True

    @_doc("Issue a tool through the self-checkout workflow; needs the uploaded issue photo (signed)", "kiosk_issue",
          "kiosk_loan", code=201, description=KIOSK_REPLAY, conflict=KIOSK_CONFLICT)
    def post(self, request, sid):
        return Response(kiosk.issue(request.user, sid, request.data), status=201)


class AdapterKioskReturnView(SignedKioskView):
    gate_in_handler = True

    @_doc("Return a tool through the self-checkout workflow; needs the return photo and a remark (signed)",
          "kiosk_return", "kiosk_loan", description=KIOSK_RETURN_REPLAY, conflict=KIOSK_CONFLICT)
    def post(self, request, sid):
        # The return contract has always been 200; identical retries replay that original 200.
        return Response(kiosk.return_(request.user, sid, request.data))


class SignedWatchView(SignedAdapterView):
    adapter_feature = VIDEO_SWITCH


class AdapterMediaSignalView(SignedWatchView):
    handler_gate_methods = ("POST",)

    @extend_schema(tags=[TAG], summary="Adapter side of the WebRTC signaling relay (signed)", parameters=[AFTER],
                   responses={200: RESPONSES["signal_poll"], **ERRORS})
    def get(self, request, watch_id):
        after = request.query_params.get("after", "0")
        decimal = after.isdecimal()
        limit = get_int_max_str_digits() or int_info.default_max_str_digits
        schema = obj({"after": text(limit)}) if decimal else {}
        check_storable(schema, {"after": after}, label="query")
        return Response(media.adapter_poll(request.user, watch_id, int(after) if decimal else 0))

    @_doc("Send an SDP offer/answer or ICE candidate to the viewer (signed)", "signal", "signal_sent", code=201)
    def post(self, request, watch_id):
        return Response(media.adapter_signal(request.user, watch_id, request.data), status=201)


class AdapterMediaSnapshotView(SignedWatchView):
    gate_in_handler = True

    @_doc("Upload one still while a watch is open (signed; cached for a minute, never stored)", "frame", "frame",
          code=201)
    def post(self, request, watch_id):
        return Response(media.store_frame(request.user, watch_id, request.data), status=201)


class AdapterMediaRecordingView(SignedWatchView):
    gate_in_handler = True

    @extend_schema(
        tags=[TAG], summary="Presigned upload for an opt-in recording clip (signed)",
        request=REQUESTS["recording"],
        responses={**ERRORS, 201: RESPONSES["recording"],
                   400: OpenApiResponse(DeviceErrorSerializer, description="invalid_payload, upload_limit or content_type_not_allowed."),
                   409: OpenApiResponse(DeviceReportErrorSerializer, description="recording_already_requested or adapter_media_bytes_quota_reached.")},
    )
    def post(self, request, watch_id):
        return Response(media.recording_upload(request.user, watch_id, request.data), status=201)
