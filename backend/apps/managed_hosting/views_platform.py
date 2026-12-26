"""Superadmin managed-hosting screens (#187A, #190 web parity). Every route 404s while
MANAGED_PLANS_ENABLED is off; writes need recent re-authentication and are audited."""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace_rows
from apps.makerspaces.models import Makerspace
from apps.openapi_errors import errors
from apps.payments import account_change_notice

from .extra_payments import refund_extra_payment
from . import billing, plans, serializers as s
from .availability import require_plans_enabled
from .plan_overlimit import over_limit_summary
from .models import HostingInvoice, HostingPlan, PlatformHostingBillingSettings, SpacePlanAssignment
from django.utils.translation import gettext

TAGS = ["Managed hosting"]


class _Platform(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveSuperAdmin]

    def initial(self, request, *args, **kwargs):
        require_plans_enabled()
        super().initial(request, *args, **kwargs)

    def handle_exception(self, exc):
        if isinstance(exc, DjangoValidationError):
            exc = PermissionDenied(" ".join(exc.messages))
        return super().handle_exception(exc)


class PlanListCreateView(_Platform):
    @extend_schema(tags=TAGS, summary="List hosting plans", responses={200: s.HostingPlanSerializer(many=True),
                                                                     **errors(401, 403, 404)})
    def get(self, request):
        return Response(s.HostingPlanSerializer(HostingPlan.objects.all(), many=True).data)

    @extend_schema(tags=TAGS, summary="Create a hosting plan", request=s.HostingPlanSerializer,
                   responses={201: s.HostingPlanSerializer, **errors(400, 401, 403, 404)})
    def post(self, request):
        body = s.HostingPlanSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        plan = plans.save_plan(request.user, body.validated_data)
        return Response(s.HostingPlanSerializer(plan).data, status=status.HTTP_201_CREATED)


class PlanDetailView(_Platform):
    @extend_schema(tags=TAGS, summary="Read a hosting plan", responses={200: s.HostingPlanSerializer,
                                                                      **errors(401, 403, 404)})
    def get(self, request, pk):
        return Response(s.HostingPlanSerializer(get_object_or_404(HostingPlan, pk=pk)).data)

    @extend_schema(tags=TAGS, summary="Change a hosting plan", request=s.HostingPlanSerializer,
                   parameters=[OpenApiParameter("dry_run", bool, description="Preview: run the full save, return the "
                                                "same `over_limit` summary, then roll everything back (no plan change, no audit row).")],
                   description="Checks every space on the plan (decision 2035): `over_limit` lists the first 50 "
                               "affected spaces by ID, `over_limit_total` counts all of them and `checked` is the "
                               "number of assignments scanned (both 0 when no limit, module or active flag changed). "
                               "New writes over a limit are refused with `plan_limit_reached`.",
                   responses={200: s.HostingPlanPatchResultSerializer, **errors(400, 401, 403, 404)})
    def patch(self, request, pk):
        plan = get_object_or_404(HostingPlan, pk=pk)
        body = s.HostingPlanSerializer(plan, data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        dry_run = request.query_params.get("dry_run", "").lower() in ("1", "true", "yes")
        # A preview runs the REAL save (same auth, validation, row lock) inside a transaction it then rolls back, so
        # the summary is by construction the one the real save returns, and nothing (plan row, audit row) persists.
        with transaction.atomic():
            saved = plans.save_plan(request.user, body.validated_data, plan)
            data = dict(s.HostingPlanSerializer(saved).data)
            touched = {"limits", "allowed_modules", "is_active"} & set(body.validated_data)
            if touched:
                # Decision 2035 / line-platform-02-r2 P2-F6: always scan every assignment, never stop at 50.
                data.update(over_limit_summary(saved, full_scan=True))
            else:
                data.update(over_limit=[], over_limit_total=0, checked=0)
            data["dry_run"] = dry_run
            if dry_run:
                transaction.set_rollback(True)
        return Response(data)


class SpacePlanView(_Platform):
    @extend_schema(tags=TAGS, summary="Read a space's hosting plan",
                   description="Answers an empty body when the space has no plan (the fair-use defaults apply).",
                   responses={200: OpenApiResponse(s.HostingPlanAssignmentSerializer, description="The plan, or an empty body when there is none."), **errors(401, 403, 404)})
    def get(self, request, makerspace_id):
        get_object_or_404(Makerspace, pk=makerspace_id)
        row = SpacePlanAssignment.objects.select_related("plan").filter(makerspace_id=makerspace_id).first()
        return Response(s.HostingPlanAssignmentSerializer(row).data if row else None)

    @extend_schema(tags=TAGS, summary="Assign a hosting plan (with an optional trial)",
                   request=s.HostingPlanAssignRequestSerializer,
                   responses={200: s.HostingPlanAssignmentSerializer, **errors(400, 401, 403, 404)})
    def put(self, request, makerspace_id):
        get_object_or_404(Makerspace, pk=makerspace_id)
        body = s.HostingPlanAssignRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        row = plans.assign(request.user, makerspace_id, body.validated_data["plan_id"],
                           trial_days=body.validated_data["trial_days"])
        return Response(s.HostingPlanAssignmentSerializer(row).data)

    @extend_schema(request=None, tags=TAGS, summary="Remove a space's hosting plan (fair-use defaults apply again)",
                   responses={204: OpenApiResponse(description="Removed."), **errors(401, 403, 404)})
    def delete(self, request, makerspace_id):
        get_object_or_404(Makerspace, pk=makerspace_id)
        plans.unassign(request.user, makerspace_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class InvoiceListCreateView(RecentReauthenticationMixin, GenericAPIView):
    permission_classes = [IsActiveSuperAdmin]
    serializer_class = s.HostingInvoiceSerializer

    def initial(self, request, *args, **kwargs):
        require_plans_enabled()
        super().initial(request, *args, **kwargs)

    @extend_schema(tags=TAGS, summary="List hosting invoices",
                   parameters=[OpenApiParameter("makerspace", int), OpenApiParameter("status", str)],
                   responses={200: s.HostingInvoiceSerializer(many=True), **errors(401, 403, 404)})
    def get(self, request):
        rows = HostingInvoice.objects.select_related("makerspace").prefetch_related("receipts__recorded_by")
        if (request.query_params.get("makerspace") or "").isdigit():
            rows = rows.filter(makerspace_id=int(request.query_params["makerspace"]))
        if request.query_params.get("status") in HostingInvoice.Status.values:
            rows = rows.filter(status=request.query_params["status"])
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(s.HostingInvoiceSerializer(page, many=True).data)

    @extend_schema(tags=TAGS, summary="Record a hosting invoice for a space", request=s.HostingInvoiceCreateSerializer,
                   parameters=[OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER)],
                   responses={201: s.HostingInvoiceSerializer, **errors(400, 401, 403, 404, 409)})
    def post(self, request):
        body = s.HostingInvoiceCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        row = billing.create_invoice(request.user, body.validated_data,
                                     operation_key=request.headers.get("Idempotency-Key", "").strip())
        return Response(s.HostingInvoiceSerializer(row).data, status=status.HTTP_201_CREATED)


class InvoicePaymentView(_Platform):
    @extend_schema(tags=TAGS, summary="Record an offline payment receipt", request=s.HostingInvoicePaymentSerializer,
                   responses={200: s.HostingInvoiceSerializer, **errors(400, 401, 403, 404, 409)})
    def post(self, request, pk):
        get_object_or_404(HostingInvoice, pk=pk)
        body = s.HostingInvoicePaymentSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        return Response(s.HostingInvoiceSerializer(billing.record_payment(request.user, pk, **body.validated_data)).data)


class InvoiceVoidView(_Platform):
    @extend_schema(tags=TAGS, summary="Void an open hosting invoice", request=s.HostingInvoiceVoidSerializer,
                   responses={200: s.HostingInvoiceSerializer, **errors(400, 401, 403, 404, 409)})
    def post(self, request, pk):
        get_object_or_404(HostingInvoice, pk=pk)
        body = s.HostingInvoiceVoidSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        return Response(s.HostingInvoiceSerializer(billing.void(request.user, pk, body.validated_data["reason"])).data)


class InvoiceExtraRefundView(_Platform):
    @extend_schema(tags=TAGS, summary="Refund a payment that arrived for a settled or void invoice",
                   request=s.HostingExtraRefundSerializer,
                   responses={200: s.HostingInvoiceSerializer, **errors(400, 401, 403, 404, 409)})
    def post(self, request, pk):
        body = s.HostingExtraRefundSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        row = refund_extra_payment(request.user, pk, body.validated_data["reference"])
        return Response(s.HostingInvoiceSerializer(row).data)


class BillingSettingsView(_Platform):
    @extend_schema(tags=TAGS, summary="Read hosting billing settings",
                   responses={200: s.HostingBillingSettingsSerializer, **errors(401, 403, 404)})
    def get(self, request):
        return Response(s.HostingBillingSettingsSerializer(PlatformHostingBillingSettings.load()).data)

    @extend_schema(tags=TAGS, summary="Change hosting billing settings (secrets are write-only)",
                   request=s.HostingBillingSettingsSerializer,
                   responses={200: s.HostingBillingSettingsSerializer, **errors(400, 401, 403, 404)})
    def patch(self, request):
        with transaction.atomic():
            row = PlatformHostingBillingSettings.objects.select_for_update().get(pk=PlatformHostingBillingSettings.load().pk)
            before = {"grace_days": row.grace_days, "auto_enforce_enabled": row.auto_enforce_enabled}
            account = account_change_notice.snapshot(row, account_change_notice.HOSTING_FIELDS)
            body = s.HostingBillingSettingsSerializer(row, data=request.data, partial=True)
            body.is_valid(raise_exception=True)
            data = dict(body.validated_data)
            for field in PlatformHostingBillingSettings.SECRET_FIELDS:
                if field in data:
                    row.set_secret(field, data.pop(field))
            for name, value in data.items():
                setattr(row, name, value)
            row.updated_by = request.user
            row.save()
            account_change_notice.hosting_billing_saved(account, row)
            after = {"grace_days": row.grace_days, "auto_enforce_enabled": row.auto_enforce_enabled}
            audit.record(request.user, "managed_hosting.billing_settings_updated", makerspace=None, target=row,
                         meta={"fields": sorted(set(request.data) & set(s.HostingBillingSettingsSerializer.Meta.fields)),
                               "before": before, "after": after, "provider": row.provider})
            if before != after:
                transaction.on_commit(billing.enforce_overdue, robust=True)
        return Response(s.HostingBillingSettingsSerializer(row).data)


class BulkPlanAssignSerializer(serializers.Serializer):
    makerspace_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False, max_length=50)
    plan_id = serializers.IntegerField(min_value=1)
    trial_days = serializers.IntegerField(min_value=0, max_value=365, required=False, allow_null=True, default=None)

    def validate_makerspace_ids(self, value):
        if len(value) != len(set(value)):
            raise serializers.ValidationError(gettext("Ids must be unique."))
        return value


class BulkPlanAssignResultSerializer(serializers.Serializer):
    assigned = serializers.IntegerField(help_text="How many spaces now hold the plan.")
    makerspace_ids = serializers.ListField(child=serializers.IntegerField())


class BulkPlanAssignView(_Platform):
    """Decision 248: assign one hosting plan to up to 50 hosted spaces, all or nothing (superadmin only)."""

    @extend_schema(tags=TAGS, summary="Assign one hosting plan to many hosted spaces (all or nothing)",
                   description="Superadmin only, hosted spaces only (decision 236): an own space refuses the whole "
                               "call. 409 `bulk_failed` carries `failed_id` = the makerspace id that was refused.",
                   request=BulkPlanAssignSerializer,
                   responses={200: BulkPlanAssignResultSerializer, **errors(400, 401, 403, 404, 409)})
    def post(self, request):
        from apps.admin_api.bulk_decisions import BulkFailed

        body = BulkPlanAssignSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        ids, plan_id, days = body.validated_data["makerspace_ids"], body.validated_data["plan_id"], body.validated_data["trial_days"]
        found = set(Makerspace.objects.filter(pk__in=ids).values_list("pk", flat=True))
        missing = [pk for pk in ids if pk not in found]
        if missing:
            raise BulkFailed(missing[0], serializers.ValidationError({"makerspace_ids": gettext("Unknown makerspace.")}))
        with transaction.atomic():
            # Every space (and its privacy fence) first, by id, so two bulk calls cannot take them in opposite orders.
            list(lock_makerspace_rows(ids, role="lock_only"))
            for pk in ids:
                try:
                    with transaction.atomic():
                        plans.assign(request.user, pk, plan_id, trial_days=days)
                except (APIException, DjangoValidationError) as exc:
                    raise BulkFailed(pk, exc) from exc
        return Response({"assigned": len(ids), "makerspace_ids": ids})
