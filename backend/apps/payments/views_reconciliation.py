from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.admin_api.list_options import StaffListPagination, ORDER_PAGE_PARAMETERS, order_list

from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.accounts import rbac
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.payments.models import ManualSettlement, Payment
from apps.payments.reconciliation import (
    amend_settlement,
    list_payments,
    payment_list_action,
    reconcile_payments,
)
from apps.payments.serializers_reconciliation import (
    PaymentBulkActionSerializer,
    PaymentBulkOfflineSerializer,
    PaymentListFilterSerializer,
    PaymentOfflineSerializer,
    PaymentListResponseSerializer,
    PaymentReconciliationSerializer,
)
from apps.makerspaces.servability import servable_queryset
from apps.payments.subjects import resolve_subject_labels
from apps.payments.payment_rows_l5 import staff_row_context
from apps.payments.schemas_billing import PAYMENT_FILTER_ERROR
from apps.payments.list_person_filter import PERSON_FILTER_PARAMETERS, narrow_by_person
from apps.payments.list_refund_filter import REFUNDED_PARAMETER, narrow_refunded

ERRORS = {
    400: OpenApiResponse(ErrorSerializer, description="Invalid payment request."),
    401: OpenApiResponse(ErrorSerializer, description="Authentication required."),
    403: OpenApiResponse(ErrorSerializer, description="Permission denied."),
    404: OpenApiResponse(ErrorSerializer, description="Payment or makerspace not found."),
    409: OpenApiResponse(ErrorSerializer, description="Payment is already terminal."),
}


class PaymentListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Payments"],
        summary="List makerspace payments for reconciliation",
        description=(
            "Requires view_finance. With for_recording=true, requires record_payment and returns only "
            "pending and offline-settled charges for counter receipt work. An actor holding neither but "
            "holding manage_events in this makerspace may list with subject_type=event_registration: the "
            "result is limited to that makerspace's event-registration charges. Without that filter, or "
            "for any other subject type, such an actor receives 404."
        ),
        request=None,
        parameters=[
            *ORDER_PAGE_PARAMETERS,
            OpenApiParameter("status", OpenApiTypes.STR, enum=Payment.Status.values),
            OpenApiParameter("subject_type", OpenApiTypes.STR, enum=Payment.SubjectType.values),
            OpenApiParameter("for_recording", OpenApiTypes.BOOL),
            OpenApiParameter("due_state", OpenApiTypes.STR, enum=["overdue", "due_today", "upcoming"]),
            *PERSON_FILTER_PARAMETERS,
            REFUNDED_PARAMETER,
        ],
        responses={200: PaymentListResponseSerializer, **ERRORS,
                   400: OpenApiResponse(PAYMENT_FILTER_ERROR)},
    )
    def get(self, request, makerspace_id):
        filters = PaymentListFilterSerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        for_recording = filters.validated_data["for_recording"]
        action = payment_list_action(
            request.user, makerspace_id, for_recording=for_recording,
            subject_type=filters.validated_data.get("subject_type"),
        )
        # 593: staff standing without the finance action is 403; no standing stays 404 (INVARIANTS has no
        # finance-concealment rule that would keep the old 404).
        gate_local_action(request.user, action, servable_queryset(), field="id", pk=makerspace_id)
        queryset = list_payments(
            actor=request.user,
            makerspace_id=makerspace_id,
            **filters.validated_data,
        )
        queryset = narrow_by_person(queryset, request.query_params, include_email=rbac.can(
            request.user, rbac.Action.MANAGE_MEMBERS, makerspace_id))  # DEEP-UX-3: one person, or a search
        queryset = narrow_refunded(queryset, request.query_params)  # UX-PRO-FIX-2: money sent back
        ordering = request.query_params.get("ordering", "due_at")
        if ordering != "due_at":
            queryset = order_list(queryset, request.query_params,
                                  {"created_at", "amount", "status", "subject_type", "due_at"}, "due_at")
        pager = StaffListPagination()
        rows = pager.paginate_queryset(queryset, request, view=self)
        context = {
            "payment_subject_labels": resolve_subject_labels(rows),
            # One query for the page, not one per settled row.
            "payment_settlements": ManualSettlement.effective_for_many(rows),
            "payment_l5": staff_row_context(rows),
        }
        return pager.get_paginated_response(
            PaymentReconciliationSerializer(rows, many=True, context=context).data
        )


class _PaymentActionView(APIView):
    permission_classes = [IsActiveStaff]
    target_status = None
    #: Offline settlement carries a receipt; waiving does not, since no money moved.
    settlement_serializer = None

    def post(self, request, makerspace_id, payment_id):
        settlement = None
        if self.settlement_serializer is not None:
            payload = self.settlement_serializer(data=request.data)
            payload.is_valid(raise_exception=True)
            settlement = payload.validated_data["settlement"]
        return self.reconcile(request.user, makerspace_id, payment_id, settlement)

    def reconcile(self, actor, makerspace_id, payment_id, settlement):
        """The shared write; bodyless actions (waive) call it without decoding a request body."""
        payment = reconcile_payments(
            actor=actor,
            makerspace_id=makerspace_id,
            payment_ids=[payment_id],
            target_status=self.target_status,
            settlement=settlement,
        )[0]
        context = {
            "payment_subject_labels": resolve_subject_labels([payment])
        }
        return Response(PaymentReconciliationSerializer(payment, context=context).data)


class PaymentMarkOfflineView(_PaymentActionView):
    target_status = Payment.Status.PAID_OFFLINE
    settlement_serializer = PaymentOfflineSerializer

    @extend_schema(
        tags=["Payments"], summary="Mark a payment paid offline",
        description="Requires record_payment or the existing scoped payment-subject authority. Appends an audited manual settlement receipt.",
        request=PaymentOfflineSerializer,
        responses={200: PaymentReconciliationSerializer, **ERRORS},
    )
    def post(self, request, makerspace_id, payment_id):
        return super().post(request, makerspace_id, payment_id)


class PaymentWaiveView(_PaymentActionView):
    target_status = Payment.Status.WAIVED

    @extend_schema(
        tags=["Payments"], summary="Waive a payment", request=None,
        responses={200: PaymentReconciliationSerializer, **ERRORS},
    )
    def post(self, request, makerspace_id, payment_id):
        return self.reconcile(request.user, makerspace_id, payment_id, None)


class PaymentSettlementAmendView(APIView):
    """Append a corrected receipt to an already-settled charge."""

    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Payments"], summary="Correct how a settled payment was received",
        description="Requires record_payment or the existing scoped payment-subject authority. Appends a correction; the original receipt remains immutable.",
        request=PaymentOfflineSerializer,
        responses={200: PaymentReconciliationSerializer, **ERRORS},
    )
    def post(self, request, makerspace_id, payment_id):
        payload = PaymentOfflineSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        receipt = amend_settlement(
            actor=request.user,
            makerspace_id=makerspace_id,
            payment_id=payment_id,
            settlement=payload.validated_data["settlement"],
        )
        payment = receipt.payment
        return Response(
            PaymentReconciliationSerializer(
                payment,
                context={"payment_subject_labels": resolve_subject_labels([payment])},
            ).data
        )


class _PaymentBulkActionView(APIView):
    permission_classes = [IsActiveStaff]
    target_status = None
    request_serializer = PaymentBulkActionSerializer

    def post(self, request, makerspace_id):
        payload = self.request_serializer(data=request.data)
        payload.is_valid(raise_exception=True)
        # One receipt covers the batch: staff settling several charges in one handover
        # took the money once, and splitting it into per-row receipts would invent detail
        # nobody entered.
        payments = reconcile_payments(
            actor=request.user,
            makerspace_id=makerspace_id,
            payment_ids=payload.validated_data["ids"],
            target_status=self.target_status,
            settlement=payload.validated_data.get("settlement"),
        )
        context = {
            "payment_subject_labels": resolve_subject_labels(payments)
        }
        return Response(
            PaymentReconciliationSerializer(payments, many=True, context=context).data
        )


class PaymentBulkMarkOfflineView(_PaymentBulkActionView):
    target_status = Payment.Status.PAID_OFFLINE
    request_serializer = PaymentBulkOfflineSerializer

    @extend_schema(
        tags=["Payments"], summary="Mark payments paid offline in one transaction",
        description="Requires record_payment or the existing scoped payment-subject authority for every charge in the batch.",
        request=PaymentBulkOfflineSerializer,
        responses={200: PaymentReconciliationSerializer(many=True), **ERRORS},
    )
    def post(self, request, makerspace_id):
        return super().post(request, makerspace_id)


class PaymentBulkWaiveView(_PaymentBulkActionView):
    target_status = Payment.Status.WAIVED

    @extend_schema(
        tags=["Payments"], summary="Waive payments in one transaction",
        request=PaymentBulkActionSerializer,
        responses={200: PaymentReconciliationSerializer(many=True), **ERRORS},
    )
    def post(self, request, makerspace_id):
        return super().post(request, makerspace_id)
