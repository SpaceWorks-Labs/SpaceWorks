from collections.abc import Mapping

from django.utils.functional import cached_property
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, PolymorphicProxySerializer, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ParseError, PermissionDenied, UnsupportedMediaType
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.apiclients.throttling import MemberPrincipalRateThrottle
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.contact_verification import check_code
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.models import PublicToolLoan
from apps.hardware_requests.kit_contact_preview import ContactKitPreviewInputSerializer, contact_kit_rows
from apps.hardware_requests import guest_lending
from apps.hardware_requests import self_checkout_contact as contact_flow
from apps.hardware_requests import self_checkout_workflow
from apps.hardware_requests.self_checkout_evidence import handover_fingerprint, replayed_handover
from apps.hardware_requests.self_checkout_serializers import (
    ContactEvidenceUrlRequestSerializer,
    ContactToolCheckoutSerializer,
    ContactToolScanSerializer,
    PublicToolCheckoutSerializer,
    PublicToolEvidenceUrlRequestSerializer,
    PublicToolEvidenceUrlResponseSerializer,
    PublicToolLoanSerializer,
    PublicToolScanSerializer, PublicToolReturnChecklistSerializer,
)
from apps.inventory.kit_serializers import KitPreviewSerializer
from apps.hardware_requests.throttles import AnonymousRequestIpBurstThrottle, AnonymousRequestIpHourThrottle
from apps.hardware_requests.view_helpers import PUBLIC_ERROR_RESPONSES
from apps.makerspaces.editions import require_public_surface
from apps.makerspaces.guards import require_feature
from apps.makerspaces.lookup import get_public_makerspace
from apps.makerspaces.request_access import uses_contact_path
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.openapi import (
    PUBLIC_API_AUTH_PARAMETERS,
    PUBLIC_TOOL_CHECKOUT_EXAMPLE,
    PUBLIC_TOOL_SCAN_EXAMPLE,
)

CONTACT_NOTE = (
    "Signed-in member account where the makerspace has member accounts. Without them "
    "(bootstrap `request_access: contact`) everyone sends `contact_name`, `contact_phone`, "
    "`contact_email` and an `email_code` from `requests/email-code`, plus the "
    "`evidence_grant` the upload URL returned; evidence rules are unchanged (#91)."
)


class _PublicToolView(APIView):
    """Account-less calls are admitted only where the space has no member accounts
    (`self_checkout_contact.contact_mode`); everywhere else a signed-in account is needed."""

    permission_classes = [AllowAny]
    throttle_classes = [MemberPrincipalRateThrottle, AnonymousRequestIpBurstThrottle, AnonymousRequestIpHourThrottle]

    @cached_property
    def throttle_signed_in_contacts(self):
        """An account gives no extra budget on the contact path; members of a space with accounts keep theirs."""
        return uses_contact_path(self.request, get_public_makerspace(self.kwargs["makerspace_slug"]))


class PublicToolEvidenceUploadUrlView(_PublicToolView):
    throttle_scope = "public_tool_checkout"

    @extend_schema(
        tags=["Public requests"],
        summary="Create a public self-checkout evidence upload URL",
        description=CONTACT_NOTE,
        auth=[{"jwtAuth": []}, {}],
        parameters=PUBLIC_API_AUTH_PARAMETERS,
        request=PublicToolEvidenceUrlRequestSerializer,
        responses={201: PublicToolEvidenceUrlResponseSerializer, **PUBLIC_ERROR_RESPONSES,
                   400: OpenApiResponse(ErrorSerializer, description="Invalid upload; upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
                   409: OpenApiResponse(ErrorSerializer, description="storage_evidence_bytes_quota_reached.")},
    )
    def post(self, request, makerspace_slug, *args, **kwargs):
        makerspace = _public_tool_makerspace(makerspace_slug)
        data = request.data
        evidence_type = data.get("evidence_type") if isinstance(data, Mapping) else None
        taking = evidence_type == EvidencePhoto.EvidenceType.ISSUE
        returning = evidence_type == EvidencePhoto.EvidenceType.RETURN
        if not returning:
            require_feature(makerspace, "inventory.self_checkout")
        if returning:
            _require_return_access(request, makerspace)
        contact = contact_flow.contact_mode(request, makerspace, taking=taking)
        if contact:
            serializer = ContactEvidenceUrlRequestSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            # Each presign reserves the space's storage, so the address is proven first; the handover spends the code.
            check_code(makerspace, data["contact_email"], data["email_code"])
            return contact_flow.issue_upload(
                makerspace, data, uploader=contact_flow.principal(makerspace), actor=None,
                contact_email=data["contact_email"],
            )
        # Issue evidence is the first step of taking a tool (lapsed-term rule, guest borrowing mode);
        # return evidence never is. Decision 223: a live guest pass admits a non-member.
        guest_lending.admit_self_checkout(makerspace, request.user, taking=taking)
        serializer = PublicToolEvidenceUrlRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        return contact_flow.issue_upload(makerspace, data, uploader=request.user, actor=request.user)


class PublicToolCheckoutView(_PublicToolView):
    throttle_scope = "public_tool_checkout"

    @extend_schema(
        tags=["Public requests"],
        summary="Check out a public tool by QR",
        description=CONTACT_NOTE + " Successful checkout records an issued confirmation for the authenticated borrower or confirmed same-loan email contact, and scoped staff.",
        auth=[{"jwtAuth": []}, {}],
        parameters=PUBLIC_API_AUTH_PARAMETERS,
        request=PublicToolCheckoutSerializer,
        responses={200: PublicToolLoanSerializer, 201: PublicToolLoanSerializer, **PUBLIC_ERROR_RESPONSES},
        examples=[PUBLIC_TOOL_CHECKOUT_EXAMPLE],
    )
    def post(self, request, makerspace_slug, *args, **kwargs):
        makerspace = _public_tool_makerspace(makerspace_slug)
        require_feature(makerspace, "inventory.self_checkout")
        contact = contact_flow.contact_mode(request, makerspace, taking=True)
        if not contact:
            # Checking out is borrowing, so the optional lapsed-term rule applies exactly
            # as it does to a reviewed request. Returning a tool is never gated by it.
            guest_lending.admit_self_checkout(makerspace, request.user, taking=True)
        serializer = (ContactToolCheckoutSerializer if contact else PublicToolCheckoutSerializer)(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        fingerprint, prior = _handover_replay(request, makerspace, data, contact, returning=False)
        if prior is not None:
            return Response(PublicToolLoanSerializer(prior).data)
        identity = contact_flow.confirmed_identity(makerspace, data) if contact else None
        loan = self_checkout_workflow.checkout_tool(
            makerspace,
            identity.principal if identity else request.user,
            data["payload"],
            evidence_id=data["evidence_id"],
            remark=data.get("remark", ""),
            kit_checklist=data["kit_checklist"],
            contact=identity, fingerprint=fingerprint,
        )
        outcome = status.HTTP_200_OK if getattr(loan, "_handover_replayed", False) else status.HTTP_201_CREATED
        return Response(PublicToolLoanSerializer(loan).data, status=outcome)


class PublicToolReturnView(_PublicToolView):
    throttle_scope = "public_tool_return"

    @extend_schema(
        tags=["Public requests"],
        summary="Return a public tool by QR",
        description=CONTACT_NOTE + " Outstanding self-checkout loans remain returnable after checkout is switched off. Successful evidence-backed return records one final return-outcome confirmation. Existing hardware channel preferences and mandatory policy apply.",
        auth=[{"jwtAuth": []}, {}],
        parameters=[*PUBLIC_API_AUTH_PARAMETERS, OpenApiParameter(
            "checklist", bool, description="Preview the caller's outstanding return checklist without returning the loan.")],
        request=PolymorphicProxySerializer(component_name="PublicToolReturnInput", serializers=[
            PublicToolScanSerializer, ContactToolScanSerializer, ContactKitPreviewInputSerializer,
            PublicToolReturnChecklistSerializer,
        ], resource_type_field_name=None),
        responses={200: PolymorphicProxySerializer(component_name="PublicToolReturnResult", serializers=[
            PublicToolLoanSerializer, KitPreviewSerializer,
        ], resource_type_field_name=None), **PUBLIC_ERROR_RESPONSES},
        examples=[PUBLIC_TOOL_SCAN_EXAMPLE],
    )
    def post(self, request, makerspace_slug, *args, **kwargs):
        makerspace = _public_tool_makerspace(makerspace_slug)
        try:
            _require_return_access(request, makerspace)
        except (NotFound, PermissionDenied):
            prior = _completed_return_after_gate_refusal(request, makerspace)
            if prior is None:
                raise
            return Response(PublicToolLoanSerializer(prior).data)
        contact = contact_flow.contact_mode(request, makerspace)
        if not contact:
            guest_lending.admit_self_checkout(makerspace, request.user, taking=False)
        if request.query_params.get("checklist") == "true":
            from apps.hardware_requests.kit_views import member_return_kit_rows

            preview = (ContactKitPreviewInputSerializer if contact else PublicToolReturnChecklistSerializer)(
                data={**request.data, "phase": "return"} if isinstance(request.data, Mapping) else request.data)
            preview.is_valid(raise_exception=True)
            rows = (contact_kit_rows(makerspace, preview.validated_data) if contact
                    else member_return_kit_rows(makerspace, request.user, preview.validated_data["payload"]))
            return Response(KitPreviewSerializer({"components": rows}).data)
        serializer = (ContactToolScanSerializer if contact else PublicToolScanSerializer)(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        fingerprint, prior = _handover_replay(request, makerspace, data, contact, returning=True)
        if prior is not None:
            return Response(PublicToolLoanSerializer(prior).data)
        identity = contact_flow.confirmed_identity(makerspace, data) if contact else None
        loan = self_checkout_workflow.return_tool(
            makerspace,
            identity.principal if identity else request.user,
            data["payload"],
            evidence_id=data["evidence_id"],
            remark=data["remark"],
            report_problem=data["report_problem"],
            problem_note=data["problem_note"],
            kit_checklist=data["kit_checklist"],
            contact=identity, fingerprint=fingerprint,
        )
        return Response(PublicToolLoanSerializer(loan).data)


def _completed_return_after_gate_refusal(request, makerspace):
    """An exact retry may read its completed return after the final open loan is gone.

    Requests without that receipt keep the original admission refusal. The receipt
    cannot authorize a new handover, a checklist preview or an evidence upload.
    """
    if request.query_params.get("checklist") == "true":
        return None
    contact = uses_contact_path(request, makerspace)
    if contact and getattr(request.user, "access_status", None) == "restricted":
        return None
    try:
        serializer = (ContactToolScanSerializer if contact else PublicToolScanSerializer)(data=request.data)
    except (ParseError, UnsupportedMediaType):
        return None
    if not serializer.is_valid():
        return None
    data = serializer.validated_data
    _, prior = _handover_replay(request, makerspace, data, contact, returning=True)
    if prior is None:
        return None
    if contact:
        from .contact_identity import grant_matches
        from .contact_verification import email_key

        key = email_key(makerspace, data["contact_email"])
        return prior if grant_matches(makerspace, data["evidence_grant"], data["evidence_id"], key) else None
    guest_lending.admit_self_checkout(makerspace, request.user, taking=False)
    return prior


def _handover_replay(request, makerspace, data, contact, *, returning):
    fingerprint = handover_fingerprint(data, contact=contact)
    owner = makerspace.anonymous_requester_id if contact else request.user.pk
    return fingerprint, replayed_handover(makerspace, owner, data["evidence_id"], fingerprint, returning=returning)


def _require_return_access(request, makerspace):
    contact = uses_contact_path(request, makerspace)
    enabled = feature_enabled(makerspace, "inventory.self_checkout")
    restricted = getattr(request.user, "access_status", None) == "restricted"
    if enabled and not restricted:
        return
    if restricted and contact:
        raise PermissionDenied()
    # Contact-mode ownership is proved at return by the code, evidence grant and
    # email fingerprint. Its temporary upload URL carries no loan information.
    owner_id = makerspace.anonymous_requester_id if contact else request.user.pk
    if PublicToolLoan.objects.filter(
        makerspace=makerspace, requester_id=owner_id,
        source=PublicToolLoan.Source.PUBLIC_SELF_CHECKOUT, status=PublicToolLoan.Status.CHECKED_OUT,
    ).exists():
        return
    if restricted and enabled:
        raise PermissionDenied()
    require_feature(makerspace, "inventory.self_checkout")


def _require_module(makerspace, module_key):
    if not module_enabled(makerspace, module_key):
        from apps.makerspaces.guards import module_off
        raise module_off(module_key)


def _public_tool_makerspace(makerspace_slug):
    """The public tool routes are LOAN routes: an edition that hides the loan spine
    (`events`, `bookings`) makes them answer 404, like the catalogue and the request form.
    """
    require_public_surface("request_workflow")
    return get_public_makerspace(makerspace_slug)
