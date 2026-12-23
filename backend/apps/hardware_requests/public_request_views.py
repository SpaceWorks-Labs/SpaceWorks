from django.utils.translation import gettext
import uuid
from types import SimpleNamespace

from django.db import transaction
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotAuthenticated, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.apiclients.throttling import MemberPrincipalRateThrottle
from apps.hardware_requests import workflow
from apps.hardware_requests.contact_identity import confirm_contact
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.request_workflow import RequesterSnapshot
from apps.hardware_requests.serializers import (
    ContactRequestSubmitSerializer,
    PublicRequestSubmitSchemaSerializer,
    RequestSubmitResponseSerializer,
    RequestSubmitSerializer,
)
from apps.hardware_requests.submission_idempotency import IDEMPOTENCY_HEADER, SubmissionKey
from apps.hardware_requests.throttles import AnonymousRequestIpBurstThrottle, AnonymousRequestIpHourThrottle
from apps.hardware_requests.view_helpers import (
    PUBLIC_ERROR_RESPONSES,
)
from apps.inventory.event_only import refuse_event_only
from apps.inventory.requestable_products import requestable_products
from apps.makerspaces.lookup import get_public_makerspace
from apps.makerspaces.guards import require_feature
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.request_access import require_current_term, uses_contact_path
from apps.hardware_requests.guest_lending import admit_borrower
from apps.presence.guard import require_active_account, require_active_member_presence  # noqa: F401 (re-exported)
from apps.openapi import (
    PUBLIC_API_AUTH_PARAMETERS,
    PUBLIC_REQUEST_CONTACT_SUBMIT_EXAMPLE,
    PUBLIC_REQUEST_SUBMIT_EXAMPLE,
)


class RequestSubmitView(APIView):
    """Submit a borrow request (owner decision #80).

    A space WITH member accounts requires a signed-in account: the requester is
    ``request.user`` and the contact snapshot is account-derived (an anonymous POST is a
    401). A space WITHOUT member accounts has accounts for staff only, so EVERY request
    there takes the contact path, signed in or not (owner decision #91): name, phone and
    email are required, the email must carry the one-time code from
    ``requests/email-code``, and the request is recorded against the space's inert
    principal with an encrypted contact snapshot.
    """

    permission_classes = [AllowAny]
    # Declared, not chosen in post(): DRF applies them in initial(), before the handler,
    # and each IP budget skips authenticated callers (see `throttles`).
    throttle_classes = [
        MemberPrincipalRateThrottle,
        AnonymousRequestIpBurstThrottle,
        AnonymousRequestIpHourThrottle,
    ]
    throttle_scope = "public_request_submit"

    @extend_schema(
        tags=["Public requests"],
        summary="Submit public borrow request",
        description=(
            "Signed-in account required where the makerspace has member accounts. Without "
            "member accounts (bootstrap `request_access: contact`) send `contact_name`, "
            "`contact_phone`, `contact_email` and the `email_code` mailed by "
            "`requests/email-code`; no account is used."
        ),
        auth=[{"jwtAuth": []}, {}],
        parameters=[*PUBLIC_API_AUTH_PARAMETERS, IDEMPOTENCY_HEADER],
        request=PublicRequestSubmitSchemaSerializer,
        responses={201: RequestSubmitResponseSerializer, **PUBLIC_ERROR_RESPONSES,
                   400: OpenApiResponse(
                       {"type": "object", "additionalProperties": {},
                        "properties": {"feature": {"type": "string"}}},
                       description="Invalid submission, wrong email code or loans feature disabled.",
                   ),
                   409: OpenApiResponse(ErrorSerializer, description="Conflict, including idempotency_key_reused for signed-in submissions."),
                   423: OpenApiResponse(ErrorSerializer, description="Tenant frozen for migration.")},
        examples=[PUBLIC_REQUEST_SUBMIT_EXAMPLE, PUBLIC_REQUEST_CONTACT_SUBMIT_EXAMPLE],
    )
    def post(self, request, makerspace_slug, *args, **kwargs):
        makerspace = get_public_makerspace(makerspace_slug)
        require_feature(makerspace, "loans.enabled")
        # Without member accounts everyone uses the contact form, even a signed-in staff
        # or organisation account (#91); a walk-in's claim session keeps its person record.
        contact = uses_contact_path(request, makerspace)
        if not contact and not request.user.is_authenticated:
            raise NotAuthenticated()
        _require_module(makerspace, "request_workflow")
        if not contact:
            if module_enabled(makerspace, "membership"):
                admit_borrower(makerspace, request.user)  # decision 223: a member, or a live guest pass that borrows
            else:
                # Waiver acceptance lives on MakerspaceMembership and cannot be recorded
                # with membership off; staff acceptance is the proposal-time control.
                require_active_account(request.user, makerspace)
        from apps.hardware_requests.loan_eligibility import require_loan_eligible, require_no_overdue_block  # decision 977
        eligibility_actor = None if contact else request.user
        require_loan_eligible(eligibility_actor, makerspace)
        if _honeypot_filled(request.data):
            return _honeypot_response()

        serializer = (ContactRequestSubmitSerializer if contact else RequestSubmitSerializer)(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        data.pop("website", None)

        submission_key = None
        if not contact:
            submission_key = SubmissionKey.parse(
                request.headers.get("Idempotency-Key"), actor=request.user, operation="submit", payload=data,
            )
            if submission_key is not None:
                prior = submission_key.replay(makerspace)
                if prior is not None:
                    return _created_response(prior)

        product_ids = [item["product_id"] for item in data["items"]]
        products = _requestable_products(product_ids, makerspace)
        if len(products) != len(product_ids):
            raise ValidationError(
                {"items": gettext("One or more products are unavailable for request.")}
            )
        refuse_event_only(products.values())  # Only name products visible in this public catalogue.
        require_loan_eligible(eligibility_actor, makerspace, product_ids)  # per-product `loan` overrides

        if contact:
            identity = confirm_contact(makerspace, data)
            principal, actor, marker, key = identity.principal, None, identity.marker, identity.key
            # Decision 2189: only after the code is confirmed, so it cannot probe someone else's loans.
            require_no_overdue_block(None, makerspace, contact_key=key)
            snapshot = RequesterSnapshot(
                username="", name=identity.name, email=identity.email, phone=identity.phone,
            )
        else:
            principal, actor, marker, key = request.user, request.user, "", ""
            snapshot = RequesterSnapshot(
                username=request.user.username, name=request.user.display_name,
                email=request.user.email, phone=request.user.phone,
            )
        with transaction.atomic():
            hardware_request = workflow.submit_request(
                makerspace,
                [
                    {
                        "product": products[item["product_id"]],
                        "quantity": item["quantity"],
                    }
                    for item in data["items"]
                ],
                data["requested_for"],
                requester_principal=principal,
                contact_snapshot=snapshot,
                audit_actor=actor,
                account_less_marker=marker,
                contact_key=key,
                pickup_from=data.get("pickup_from"),
                pickup_until=data.get("pickup_until"),
                waitlist_entry_id=None if contact else data.get("waitlist_entry_id"),
                submission_key=submission_key,
            )
            if contact:
                identity.spend()
        return _created_response(hardware_request)


def _created_response(hardware_request):
    return Response(
        RequestSubmitResponseSerializer(hardware_request).data,
        status=status.HTTP_201_CREATED,
    )


def _honeypot_response():
    decoy = SimpleNamespace(
        public_token=uuid.uuid4(),
        status=HardwareRequest.Status.PENDING_APPROVAL,
    )
    return Response(
        RequestSubmitResponseSerializer(decoy).data,
        status=status.HTTP_201_CREATED,
    )


def _honeypot_filled(payload):
    """True if the hidden anti-spam `website` field was populated. Real browsers never
    fill it; bots that auto-fill every field do. Read defensively from the raw payload."""
    try:
        value = payload.get("website", "")
    except AttributeError:
        return False
    return value is not None and bool(str(value).strip())


def _requestable_products(product_ids, makerspace):
    return {
        product.pk: product
        for product in requestable_products(makerspace, event_context=True).filter(pk__in=product_ids)
    }


def _require_module(makerspace, module_key):
    from apps.makerspaces.editions import require_public_surface

    require_public_surface(module_key)
    if not module_enabled(makerspace, module_key):
        from apps.makerspaces.guards import module_off
        raise module_off(module_key)
