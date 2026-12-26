"""Community admission reads and mutations, scoped to the person or active voucher."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.lock_order import lock_makerspace, lock_makerspaces
from apps.accounts import rbac
from apps.accounts.tenant_refusal import has_standing
from apps.admin_api.permissions import active_user
from apps.audit import services as audit
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_module
from apps.groupings.assign import join_dimensions
from apps.makerspaces import membership_join_fields
from apps.makerspaces.membership_admission_settings import application_schema_for, settings_for
from apps.makerspaces.membership_plan_policy import plan_policy, public_schema
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from apps.makerspaces.platform import feature_enabled
from apps.makerspaces.serializers_admission import (
    AdmissionExportSerializer, AdmissionRequestSerializer, AdmissionVouchInputSerializer, AdmissionVouchOutcomeSerializer,
    PublicAdmissionSerializer,
)
from apps.makerspaces.servability import servable_queryset

ERRORS = {400: ErrorSerializer, 401: ErrorSerializer, 403: ErrorSerializer, 404: ErrorSerializer,
          423: ErrorSerializer, 429: ErrorSerializer, 503: ErrorSerializer}


def own_admission_space(user, makerspace_id):
    if not active_user(user):
        raise PermissionDenied()
    space = get_object_or_404(servable_queryset(), pk=makerspace_id)
    require_module(space, "membership")
    if MakerspaceMembership.objects.filter(makerspace=space, user=user, status="revoked").exists() and not MembershipRequest.objects.filter(
        makerspace=space, user=user, admission_managed=True, state__in=("requested", "awaiting_vouches", "awaiting_payment", "changes_requested",
                                "accepted_awaiting_form", "held"),
    ).exists():
        raise PermissionDenied()
    return space


def public_admission_payload(space):
    from apps.makerspaces.membership_admission_pricing import new_joiner_fee
    from apps.makerspaces.membership_admission_settings import plan_feature_needs, vouching_on
    from apps.makerspaces.membership_join_order import effective_order
    policy = settings_for(space)
    plan = policy.default_plan
    # Members can vouch when the space or any live plan joins by vouches.
    vouching = vouching_on(space, policy) or (feature_enabled(space, "membership.vouching") and plan_feature_needs(space)[0])
    fee, fee_currency = new_joiner_fee(policy, plan)  # the default plan's own fee, as it will be charged
    rule = plan_policy(space, plan, policy)  # what applies to someone who picks no plan
    return {
        "join_mode": "approval" if policy.join_mode == "vouch" and not vouching_on(space, policy) else policy.join_mode,
        "vouches_required": policy.vouches_required,
        # X9: staff-only (`visibility: server`) questions never reach the public form.
        "application_schema": public_schema(application_schema_for(space, policy)),
        "default_plan": {"id": plan.pk, "name": plan.name, "amount": str(plan.amount), "currency": plan.currency,
                         "plan_type": plan.plan_type, "interval": plan.interval, "custom_days": plan.custom_days,
                         "fixed_end_date": plan.fixed_end_date.isoformat() if plan.fixed_end_date else None,
                         "join_mode": "approval" if rule.join_mode == "vouch" and not vouching_on(space, rule) else rule.join_mode} if plan else None,
        "joining_fee": fee, "joining_fee_currency": fee_currency,
        "payment_timing": policy.payment_timing,
        "join_order": effective_order(space, policy),  # decision 975
        "invite_only": policy.join_mode == "invite_only",
        "accepts_applications": policy.join_mode not in ("invite_only", "closed"),
        "vouching": vouching,
        "join_fields": membership_join_fields.modes(space, plan),  # parity O-B2
        "groupings": join_dimensions(space),  # decision 960: dimensions the join form asks (empty while off)
    }


class PublicAdmissionView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Read public admission policy",
        auth=[], tags=["Memberships"], responses={200: PublicAdmissionSerializer, **ERRORS})
    def get(self, request, makerspace_slug):
        space = get_object_or_404(servable_queryset(), slug=makerspace_slug)
        require_module(space, "membership")
        return Response(PublicAdmissionSerializer(public_admission_payload(space)).data)


class MemberAdmissionView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Read my membership application",
        tags=["Memberships"], responses={
            200: OpenApiResponse(AdmissionRequestSerializer, description="The application, or an empty body when there is none."), **ERRORS})
    def get(self, request, makerspace_id):
        space = own_admission_space(request.user, makerspace_id)
        row = MembershipRequest.objects.filter(makerspace=space, user=request.user).select_related("admission_payment").prefetch_related("vouches__voucher").first()
        return Response(AdmissionRequestSerializer(row).data if row else None)


class MemberAdmissionExportView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Export my membership applications",
        tags=["Memberships"], responses={200: AdmissionExportSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        if not active_user(request.user):
            raise PermissionDenied()
        space = get_object_or_404(servable_queryset(), pk=makerspace_id)
        require_module(space, "membership")
        rows = MembershipRequest.objects.filter(makerspace=space, user=request.user).select_related("admission_payment").prefetch_related("vouches__voucher")
        # CEN-AE defect 3: a person with no relation to this space (no membership, no application, no staff standing) has nothing to export.
        # The documented answer stays the empty list (it never tells whether they applied), but nothing ran, so NOTHING is written:
        # audit rows are only for exports that actually run, never a row in a space the caller has no part in.
        if not (rows.exists() or MakerspaceMembership._base_manager.filter(makerspace=space, user=request.user).exists()
                or has_standing(request.user, space.pk)):
            return Response({"requests": []})
        # GET bypasses the HTTP mutation boundary, but exporting records an audit row.
        with transaction.atomic():
            lock_makerspaces((space.pk,), role="write")
            data = AdmissionRequestSerializer(rows, many=True).data
            audit.record(request.user, "membership.application_exported", makerspace=space,
                         meta={"request_count": len(data)})
        return Response({"requests": data})


class MemberAdmissionCancelView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Cancel my membership application",
        request=None, tags=["Memberships"], responses={200: AdmissionRequestSerializer, **ERRORS})
    def post(self, request, makerspace_id, request_id):
        space = own_admission_space(request.user, makerspace_id)
        with transaction.atomic():
            space = lock_makerspace(space.pk, role="write")
            require_module(space, "membership")
            row = get_object_or_404(MembershipRequest.objects.select_for_update(), pk=request_id, makerspace=space, user=request.user)
            from apps.makerspaces.membership_admission_payments import close_admission
            from apps.makerspaces.membership_admission_settings import AdmissionError
            from apps.payments.checkout_coordination import settlement_in_progress
            from apps.payments import debits
            from django.utils.translation import gettext
            if row.state == "awaiting_payment" and row.admission_payment_id and debits.pending(row.admission_payment):
                raise AdmissionError("membership_bank_payment_pending",
                                     gettext("Your bank payment is on its way. Do not pay again."))
            if row.state == "awaiting_payment" and row.admission_payment_id and settlement_in_progress(row.admission_payment):
                # Cancelling now would cancel a charge the space may hold the money for.
                raise AdmissionError("membership_payment_being_checked",
                                     gettext("The space is checking your payment. Do not pay again."))
            row = close_admission(request.user, row)
        return Response(AdmissionRequestSerializer(row).data)


class MemberAdmissionVouchView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "membership_request"

    @extend_schema(
        summary="Vouch for a membership applicant",
        description="The path takes the applicant's 8-character vouch code. Without `confirm` the answer names the applicant and records nothing.",
        request=AdmissionVouchInputSerializer, tags=["Memberships"], responses={200: AdmissionVouchOutcomeSerializer, **ERRORS})
    def post(self, request, makerspace_id, request_id):
        if not active_user(request.user):
            raise PermissionDenied()
        space = get_object_or_404(rbac.scope_by_makerspace(request.user, servable_queryset(), makerspace_field="id"), pk=makerspace_id)
        require_module(space, "membership")
        from apps.makerspaces.membership_vouching import applicant_summary, open_request_for_code, vouch_for_request
        body = AdmissionVouchInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        row = open_request_for_code(request.user, space, request_id)
        if not body.validated_data.get("confirm"):
            return Response(applicant_summary(request.user, row))
        vouch_for_request(request.user, row)
        row.refresh_from_db()
        return Response(AdmissionVouchOutcomeSerializer(row).data)
