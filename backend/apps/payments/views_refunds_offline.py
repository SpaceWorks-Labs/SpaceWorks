"""Core-ledger staff endpoint: works without the online payments rail."""

from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, deny_local
from apps.audit.command_retry import REPEAT_PARAMETER, mark_repeat
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.payments.reconciliation import with_refunds
from apps.payments.serializers_reconciliation import PaymentReconciliationSerializer
from apps.payments.serializers_refunds_offline import PaymentOfflineRefundSerializer, PaymentRefundAmendSerializer
from apps.payments.services_refunds_offline import offline_refund_queryset, record_offline_refund, amend_offline_refund
from apps.payments.subjects import resolve_subject_labels
from apps.payments.schemas_billing import MANUAL_REFUND_ERROR


IDEMPOTENCY_KEY = OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=False,
                                   description="Reuse the same key for a retry of the same receipt.")


def _refuse_without_money_out_action(user, makerspace_id):
    """Staff standing with neither record_payment, issue_request nor a subject cash action: 403 (593, 1069).

    A holder of any of them whose reach misses this payment keeps the 404; no standing keeps the 404.
    """
    from apps.payments.reconciliation_authority import CASH_RECORD_ACTIONS

    actions = (rbac.Action.RECORD_PAYMENT, rbac.Action.ISSUE_REQUEST, *CASH_RECORD_ACTIONS.values())
    if not any(rbac.can(user, action, makerspace_id) for action in actions):
        deny_local(user, makerspace_id)


class PaymentOfflineRefundView(APIView):
    permission_classes = [IsActiveStaff]
    release_deposit = False

    @extend_schema(
        tags=["Payments"], summary="Record an offline refund or release a cash loan deposit",
        description=(
            "Requires active staff and record_payment. "
            "Records money already returned on a paid_offline charge, fully or partially, "
            "with method, optional financial reference and refunded_at. The receipt is "
            "append-only and audited; all pending/succeeded refunds share one balance. "
            "No provider call or payments module is required. The Payment remains unchanged."
        ),
        parameters=[IDEMPOTENCY_KEY, REPEAT_PARAMETER], request=PaymentOfflineRefundSerializer,
        responses={
            409: OpenApiResponse(ErrorSerializer, description="idempotency_key_reused for a different refund, or refund_place_required (with `places`) when a ticket order needs to know which place the money is for, or refund_waiting_for_place (with `case_id`) while a smaller refund case for that place or charge waits."),
            200: PaymentReconciliationSerializer,
            400: OpenApiResponse(MANUAL_REFUND_ERROR, description="Invalid receipt, status or refund balance."),
            401: OpenApiResponse(ErrorSerializer, description="Authentication required."),
            403: OpenApiResponse(ErrorSerializer, description="Record payment and active status required."),
            404: OpenApiResponse(ErrorSerializer, description="Payment not found in the permitted makerspace."),
        },
    )
    def post(self, request, makerspace_id, payment_id):
        payload = PaymentOfflineRefundSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        # Scope before retrieval; guessing a foreign payment id cannot disclose it.
        allowed = offline_refund_queryset(request.user, makerspace_id)
        payment = allowed.select_related("makerspace").filter(pk=payment_id, makerspace_id=makerspace_id).first()
        if payment is None:
            _refuse_without_money_out_action(request.user, makerspace_id)
            raise NotFound(gettext("Payment not found."))
        from apps.payments.donations.refunds import refuse_direct_refund  # lane L18: gifts only via a case
        from apps.shop.refunds import refuse_direct_refund as refuse_shop_refund  # lane L22: shop sales only via a case
        refuse_shop_refund(payment)
        refuse_direct_refund(payment)
        refund = record_offline_refund(payment, actor=request.user, release_deposit=self.release_deposit,
                                       idempotency_key=request.headers.get("Idempotency-Key", ""), **payload.validated_data)
        payment = with_refunds(allowed).get(pk=payment.pk)
        return mark_repeat(Response(PaymentReconciliationSerializer(payment, context={
            "payment_subject_labels": resolve_subject_labels([payment]),
        }).data), refund)


class PaymentDepositReleaseView(PaymentOfflineRefundView):
    release_deposit = True

    @extend_schema(
        tags=["Payments"], summary="Record a deposit returned after a loan closes",
        description="Requires record_payment or subject cash authority. Accepts paid_offline loan deposits after return, closure with issue, cancellation, or pickup expiry. Records money returned in person.",
        parameters=[IDEMPOTENCY_KEY, REPEAT_PARAMETER], request=PaymentOfflineRefundSerializer,
        responses={200: PaymentReconciliationSerializer, **{
            code: OpenApiResponse(ErrorSerializer) for code in (401, 403, 404)
        }, 400: OpenApiResponse(MANUAL_REFUND_ERROR),
                   409: OpenApiResponse(ErrorSerializer, description="idempotency_key_reused for a different refund.")},
    )
    def post(self, request, makerspace_id, payment_id):
        return super().post(request, makerspace_id, payment_id)


class PaymentRefundAmendView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Payments"], summary="Append a corrected manual refund receipt",
        description="Requires record_payment. Replaces method, reference and returned date on the effective receipt; amount/currency and the original payment never change. No second refund event or transfer occurs.",
        request=PaymentRefundAmendSerializer,
        responses={200: PaymentReconciliationSerializer, **{
            code: OpenApiResponse(ErrorSerializer) for code in (400, 401, 403, 404)
        }, 400: OpenApiResponse(MANUAL_REFUND_ERROR)},
    )
    def post(self, request, makerspace_id, payment_id, refund_id):
        payload = PaymentRefundAmendSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        allowed = offline_refund_queryset(request.user, makerspace_id)
        payment = allowed.filter(pk=payment_id, makerspace_id=makerspace_id).first()
        if payment is None:
            _refuse_without_money_out_action(request.user, makerspace_id)
            raise NotFound(gettext("Payment not found."))
        amend_offline_refund(payment, refund_id=refund_id, actor=request.user, **payload.validated_data)
        payment = with_refunds(allowed).get(pk=payment.pk)
        return Response(PaymentReconciliationSerializer(payment, context={
            "payment_subject_labels": resolve_subject_labels([payment]),
        }).data)
