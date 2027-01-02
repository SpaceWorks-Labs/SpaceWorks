"""Build an absent target for the same route's read-only admission checks."""

from copy import copy
from uuid import UUID

from django.db.models import Q
from django.urls import ResolverMatch
from rest_framework.exceptions import NotFound
from rest_framework.request import Empty

from apps.accounts import rbac
from apps.makerspaces.models import Makerspace
from apps.makerspaces.origin_scope_routes import (
    BODY_SCOPED_ROUTES,
    MAKERSPACE_KWARG_ROUTES,
    MODEL_LOOKUPS,
    QR_PAYLOAD_ROUTES,
    TARGET_SET_LOOKUPS,
    authoritative_route_resolution,
)


REPORT_ROUTES = {"problem-report-resolve", "problem-report-triage"}
ROUTE_REFUSALS = REPORT_ROUTES | {"member-pledge", "public-inventory-watch", "qr-scan"}
ENROLLMENT_ROUTES = {"devices:device-enrollment-challenge", "devices:device-enrollment-complete"}
QR_CREATION_ROUTES = {"qr-boxes", "qr-containers", "qr-tools", "qr-external-assign"}


def _absent_capture(value, candidate):
    if isinstance(value, int):
        return candidate
    if isinstance(value, UUID):
        return UUID(int=candidate)
    if isinstance(value, str) and value.isdecimal():
        return str(candidate)
    # Accepted by each of Django's str, slug and path converters.
    return f"missing-{candidate}"


def missing_target(raw_request, match, original):
    from .http_tenant_resolution import declaration_for

    captured = match.captured_kwargs or {}
    declaration = declaration_for(match, raw_request.method)
    tenant_keys = (
        MAKERSPACE_KWARG_ROUTES.get(match.url_name), "makerspace_id", "makerspace_pk",
        "makerspace_slug", "public_code", "pk", "product_pk",
    )
    key = next((name for name in tenant_keys if name in captured), next(iter(captured), None))
    if declaration is not None:
        if declaration.resolver == "object":
            key = declaration.selector[0]
        elif declaration.resolver == "holder":
            key = "card_id"
        elif declaration.resolver == "bulk":
            key = None  # `decision` is a command, never an address.
    original_data = original._full_data if original is not None else getattr(raw_request, "_source_gate_body", Empty)
    data = original_data
    body_key = _body_target_key(match.url_name, data)
    if key is None and body_key is None:
        return match, data

    keys = {key} if key is not None else set()
    if match.url_name in MODEL_LOOKUPS.keys() | TARGET_SET_LOOKUPS.keys():
        # A nested route resolves the object independently of the tenant capture.
        keys.update({"pk", "product_pk"}.intersection(captured))
    try:
        for candidate in range(2**31 - 1, 2**31 - 9, -1):
            captures = {
                name: _absent_capture(value, candidate) if name in keys else value
                for name, value in captured.items()
            }
            missing = ResolverMatch(
                match.func, match.args, {**match.kwargs, **captures, **(match.extra_kwargs or {})},
                match.url_name, match.app_names, match.namespaces, match.route,
                captured_kwargs=captures, extra_kwargs=match.extra_kwargs,
            )
            raw_request.resolver_match = missing
            if body_key is not None:
                # QueryDict.copy() deep-copies values, including open upload files.
                data = copy(original_data)
                text_key = body_key in {"payload", "makerspace_slug"} or match.url_name == "device-staff-grant"
                data[body_key] = f"missing-{candidate}" if text_key else candidate
                targets = set()
                if original is not None:
                    saved_data = original._full_data
                    original._full_data = data
                    try:
                        targets, _recognized = authoritative_route_resolution(original)
                    finally:
                        original._full_data = saved_data
            else:
                targets, _recognized = authoritative_route_resolution(raw_request)
            tenant = Q(pk=candidate)
            if key in {"makerspace_slug", "public_code"}:
                value = str(captures[key])
                tenant |= Q(slug=value) | Q(public_code__iexact=value)
            if not targets - {candidate} and not Makerspace.objects.filter(tenant).exists():
                return missing, data
        # Some routes have an independent target (for example, a query pin).
        # The fallback never dispatches or reveals a lock for that target.
        return missing, data
    finally:
        raw_request.resolver_match = match


def _body_target_key(name, data):
    from .http_tenant_objects import BODY_OBJECT_TARGETS, BODY_TARGETS

    if not hasattr(data, "get"):
        return None
    if name in BODY_SCOPED_ROUTES or (name in QR_PAYLOAD_ROUTES and data.get("makerspace_id")):
        return "makerspace_id"
    if name in QR_PAYLOAD_ROUTES:
        return "payload"
    keys = BODY_TARGETS.get(name, ()) or BODY_OBJECT_TARGETS.get(name, ())[:1]
    return next((key for key in keys if data.get(key)), None)


def validate_watch_input(view):
    from apps.inventory.views_watch import WatchInputSerializer

    if view.request.method == "POST":
        WatchInputSerializer(data=view.request.data).is_valid(raise_exception=True)


def validate_qr_input(view, name):
    from apps.boxes.serializers import CreateBoxQrSerializer, CreateToolQrSerializer
    from apps.boxes.serializers_external import ExternalQrAssignSerializer

    serializer_class = {
        "qr-boxes": CreateBoxQrSerializer,
        "qr-containers": CreateBoxQrSerializer,
        "qr-tools": CreateToolQrSerializer,
        "qr-external-assign": ExternalQrAssignSerializer,
    }[name]
    serializer = serializer_class(data=view.request.data, context={"request": view.request})
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def check_route_refusal(view, name):
    """Check the read-only handler prefix for routes with object or payload authority."""
    request = view.request
    if name == "qr-scan":
        from django.utils.translation import gettext
        from rest_framework.exceptions import ValidationError
        from apps.boxes.access import scanned_qr_for_action
        from apps.boxes.serializers import QrScanSerializer, qr_target_payload
        from apps.hardware_requests.models import HardwareRequest

        serializer = QrScanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        qr = scanned_qr_for_action(
            request.user, rbac.Action.MANAGE_QR, data["payload"], makerspace_id=data.get("makerspace_id"),
        )
        view._require_qr(request.user, qr.makerspace_id)
        qr_target_payload(qr)
        request_id = data.get("request_id")
        if request_id is not None and not HardwareRequest.objects.filter(
            pk=request_id, makerspace_id=qr.makerspace_id,
        ).exists():
            raise ValidationError({"request_id": gettext("Request belongs to a different makerspace.")})
    elif name == "member-pledge":
        from django.utils.translation import gettext
        from apps.payments.donations.gates import PLEDGES, require_feature
        from apps.payments.donations.models import DonationPledge
        from apps.payments.donations.serializers_public import PledgeActionSerializer
        from apps.payments.donations.views_member import member_space

        space = member_space(request.user, view.kwargs["makerspace_id"], key=None)
        if not DonationPledge.objects.filter(makerspace=space, donor=request.user, pk=view.kwargs["pk"]).exists():
            raise NotFound(gettext("Pledge not found."))
        require_feature(space, PLEDGES)
        PledgeActionSerializer(data=request.data).is_valid(raise_exception=True)
    elif name in REPORT_ROUTES:
        from django.shortcuts import get_object_or_404
        from apps.hardware_requests.models import PublicProblemReport
        from apps.operations.views_problem_reports import _gate_problem_reports

        space = _gate_problem_reports(request.user, view.kwargs["makerspace_id"])
        get_object_or_404(PublicProblemReport.objects.filter(makerspace=space), pk=view.kwargs["pk"])
        if name == "problem-report-triage":
            view.serializer_class(data=request.data).is_valid(raise_exception=True)
    elif name == "public-inventory-watch":
        validate_watch_input(view)
        view.product(view.kwargs["makerspace_slug"], view.kwargs["pk"])


def refuse_missing_target(view, name):
    if name in QR_CREATION_ROUTES:
        validate_qr_input(view, name)
    if view.request.resolver_match.view_name in ENROLLMENT_ROUTES:
        from apps.tenant_migration.locked_device import refuse_missing_enrollment

        refuse_missing_enrollment(view)
    if name == "member-pledge":
        from apps.payments.donations.views_member import member_space

        member_space(view.request.user, view.kwargs["makerspace_id"], key=None)
    if name in {"member-refund-request", "member-refund-withdraw"}:
        from apps.payments.views_refund_member import _require_member

        _require_member(view.request.user, view.kwargs["makerspace_id"])
    if name == "public-inventory-watch":
        from apps.makerspaces.lookup import get_public_makerspace

        validate_watch_input(view)
        get_public_makerspace(view.kwargs["makerspace_slug"])
    if name == "public-technician-opt-in":
        from apps.maintenance.repairs.optin import contact_for_token
        from apps.maintenance.repairs.serializers_contacts import TechnicianOptInAcceptSerializer

        if view.request.method == "POST":
            TechnicianOptInAcceptSerializer(data=view.request.data).is_valid(raise_exception=True)
        contact_for_token(None)
    if name == "auth-claim-redeem":
        from apps.accounts.serializers_claim import ClaimRedemptionSerializer

        ClaimRedemptionSerializer(data=view.request.data).is_valid(raise_exception=True)
    from .http_tenant_protocols import missing_protocol_response

    response = missing_protocol_response(view, name)
    if response is not None:
        return response
    raise NotFound()
