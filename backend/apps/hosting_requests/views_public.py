"""Anonymous hosting-request routes on a managed platform.

Built like ``PublicInvitationRequestView``: AllowAny with DEFAULT authentication (so
the claim-session authenticator runs and refuses claim sessions), a scoped throttle,
and the availability gate as the first statement. Submissions always answer the same
202 -- honeypot, per-address overflow and a real submission are indistinguishable --
and status lookups 404 on every non-match. Confirmation resends return a uniform
202 after validation. No route takes an email as a lookup key.
"""

import logging

from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.hardware_requests.public_request_views import _honeypot_filled
from apps.hosting_requests import workflow
from apps.hosting_requests.availability import require_applications_open, require_public_available
from apps.hosting_requests.serializers import (
    ACK,
    HostingAckSerializer,
    HostingInvitationPreviewSerializer,
    HostingInvitationSubmitSerializer,
    HostingRequestStatusSerializer,
    HostingRequestSubmitSerializer,
    HostingResubmitSerializer,
    HostingTokenSerializer,
)
from apps.hosting_requests.throttles import HostingRequestEmailThrottle
from apps.hosting_requests.verification import resend_expired_confirmation
from apps.openapi_errors import errors

logger = logging.getLogger(__name__)
TAGS = ["Hosting requests"]
SUBMIT_ERRORS = errors(400, 404, 429, 503, e404="Hosting requests are not available here.")
TOKEN_ERRORS = errors(400, 404, 429, 503, e404="Unknown, expired or no longer available link.")


def _no_store(response):
    response["Cache-Control"] = "no-store"
    return response


def _ack():
    return _no_store(Response(ACK, status=status.HTTP_202_ACCEPTED))


def _email_budget_left(request, view):
    if HostingRequestEmailThrottle().allow_request(request, view):
        return True
    from apps.accounts.audit_events import fingerprint

    email = str(request.data.get("applicant_email") or "")
    logger.info("hosting_request_email_throttled", extra={"email_fingerprint": fingerprint(email)})
    return False


class HostingRequestSubmitView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "hosting_request_submit"

    @extend_schema(
        tags=TAGS, auth=[], summary="Ask to host a makerspace on this platform",
        description="Always answers 202 with the same body. A confirmation link is emailed; "
                    "the request reaches review only after the address is confirmed. At most 3 open requests "
                    "per address (further ones are silently not created); 404 while applications are closed.",
        request=HostingRequestSubmitSerializer,
        responses={202: HostingAckSerializer, **SUBMIT_ERRORS},
    )
    def post(self, request):
        require_applications_open()
        if _honeypot_filled(request.data):
            return _ack()
        serializer = HostingRequestSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if _email_budget_left(request, self):
            if workflow.create_public_capped(serializer.validated_data) is None:
                # decision 975: same 202 as any submission, so the cap never reveals an address has requests
                from apps.accounts.audit_events import fingerprint
                logger.info("hosting_request_open_cap", extra={"email_fingerprint": fingerprint(
                    str(serializer.validated_data.get("applicant_email") or ""))})
        return _ack()


class HostingRequestOpenView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "hosting_request_token"

    @extend_schema(
        tags=TAGS, auth=[], summary="Confirm a hosting request and read its status",
        description="The first call with a fresh link confirms the email address and sends "
                    "the request to review; later calls only read its status.",
        request=HostingTokenSerializer,
        responses={200: HostingRequestStatusSerializer, **TOKEN_ERRORS},
    )
    def post(self, request):
        require_public_available()
        serializer = HostingTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = workflow.open_by_token(serializer.validated_data["token"])
        return _no_store(Response(HostingRequestStatusSerializer(row).data))


class HostingRequestResendConfirmationView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "hosting_request_token"

    @extend_schema(
        tags=TAGS, auth=[], summary="Request a new hosting confirmation link using an expired one",
        description="Returns the same 202 for every token. A matching expired confirmation inside the recovery "
                    "window is replaced and emailed only to the original applicant address.",
        request=HostingTokenSerializer, responses={202: HostingAckSerializer, **SUBMIT_ERRORS},
    )
    def post(self, request):
        require_public_available()
        serializer = HostingTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        resend_expired_confirmation(serializer.validated_data["token"])
        return _no_store(Response(
            {"detail": gettext("If this link can be renewed, check your email for a fresh confirmation link.")},
            status=status.HTTP_202_ACCEPTED,
        ))


class HostingInvitationResolveView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "hosting_request_token"

    @extend_schema(
        tags=TAGS, auth=[], summary="Preview a hosting invitation",
        request=HostingTokenSerializer,
        responses={200: HostingInvitationPreviewSerializer, **TOKEN_ERRORS},
    )
    def post(self, request):
        require_public_available()
        serializer = HostingTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = workflow.resolve_invitation(serializer.validated_data["token"])
        inviter = row.inviter_organization if row.inviter_kind == "organization" else row.inviter_makerspace
        join = row.inviter_organization if workflow.join_available(row) else None
        payload = {
            "inviter_name": getattr(inviter, "name", "") or gettext("A Space Works community"),
            "join_organization_name": join.name if join is not None else None,
            "space_name": row.space_name,
            "applicant_email": row.applicant_email,
            "invite_note": row.invite_note,
            "expires_at": row.invite_expires_at,
        }
        return _no_store(Response(HostingInvitationPreviewSerializer(payload).data))


class HostingInvitationSubmitView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "hosting_request_submit"

    @extend_schema(
        tags=TAGS, auth=[], summary="Answer a hosting invitation",
        description="Replaces any earlier answer and emails a fresh confirmation link.",
        request=HostingInvitationSubmitSerializer,
        responses={202: HostingAckSerializer, **SUBMIT_ERRORS},
    )
    def post(self, request):
        require_public_available()
        if _honeypot_filled(request.data):
            return _ack()
        serializer = HostingInvitationSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        token = data.pop("token")
        if _email_budget_left(request, self):
            workflow.submit_invited(token, data)
        return _ack()


class HostingRequestResubmitView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "hosting_request_token"

    @extend_schema(
        tags=TAGS, auth=[], summary="Resubmit a hosting request after changes were requested",
        description="Only while the request is in changes_requested, with the link from the "
                    "changes email. Edits the space details, keeps the review history, and returns "
                    "the request to review (X31). 404 when resubmission is switched off.",
        request=HostingResubmitSerializer,
        responses={200: HostingRequestStatusSerializer, **errors(400, 404, 409, 410, 429, 503,
                                                               e404="Unknown or no longer available link.",
                                                               e410="The link has expired (`link_expired`); the platform "
                                                                    "team can send a new one.")},
    )
    def post(self, request):
        require_public_available()
        serializer = HostingResubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        token, note = data.pop("token"), data.pop("note", "")
        row = workflow.resubmit(token, data, note)
        return _no_store(Response(HostingRequestStatusSerializer(row).data))
