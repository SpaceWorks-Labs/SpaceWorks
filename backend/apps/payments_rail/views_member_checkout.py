"""Raising an online checkout for a member's own charge.

Split from `apps.payments.views_member` when the ledger and the rail became separately
tombstonable. The history and archived-discovery surfaces stayed core -- a member must
always be able to see what they owe and what they have paid -- while creating a provider
checkout is only meaningful on a deployment that ships the rail at all.
"""

import logging

from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_module
from apps.makerspaces.membership_plan_payment_mode import rail_blocked
from apps.payments import stripe_client
from apps.payments.availability import online_payments_enabled_for
from apps.payments.checkout_subject import PaymentSubjectCancelled, require_payable_subject
from apps.payments.checkout_coordination import settlement_in_progress
from apps.payments.checkout_expiry import live_checkout_url
from apps.payments.member_scope import member_payment_queryset
from apps.payments.models import Payment
from apps.payments.serializers import CheckoutUrlSerializer
from apps.payments.checkout_coordination import PlatformRailLimitReached
from apps.payments.services import PaymentRailConflict, PaymentSettlementPending, create_checkout_url
from apps.payments_rail.failure_log import log_provider_failure
from apps.tenant_migration.gate_errors import SourceMigrationGateError

logger = logging.getLogger(__name__)


def _settlement_pending():
    """409 while an "I paid" claim or maker-checker proposal is open (payments audit 0.12.0)."""
    return Response(
        {
            "detail": gettext("Your offline payment of this charge is waiting for staff to confirm it."),
            "code": "payment_settlement_pending",
        },
        status=status.HTTP_409_CONFLICT,
    )


class MemberPaymentCheckoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Payments"],
        summary="Generate a Checkout link for the caller's pending payment",
        request=None,
        responses={
            200: CheckoutUrlSerializer,
            401: OpenApiResponse(ErrorSerializer, description="Authentication required."),
            404: OpenApiResponse(ErrorSerializer, description="No pending charge of yours here, or module_disabled when the payments rail is off."),
            409: OpenApiResponse(ErrorSerializer, description="`payment_rail_conflict`: the charge uses the native rail; "
                                 "`payment_settlement_pending`: an offline payment awaits staff confirmation; "
                                 "`payment_subject_cancelled`: the registration, event or booking was cancelled."),
            503: OpenApiResponse(ErrorSerializer, description="`payments_unavailable`: no live online rail for this charge."),
        },
    )
    def post(self, request, makerspace_id, payment_id):
        payment = member_payment_queryset(request.user, makerspace_id).filter(
            pk=payment_id,
            status=Payment.Status.PENDING,
        ).first()
        if payment is None:
            raise NotFound()
        require_module(payment.makerspace, "payments")
        require_payable_subject(payment)
        # Checked before handing back an existing page too: a link minted before the
        # member said "I paid" would otherwise still take a second payment.
        if settlement_in_progress(payment):
            return _settlement_pending()
        # A plan can block access to an existing page, even though returning it would not mint a new rail.
        live = live_checkout_url(payment)
        allowed = not rail_blocked(payment.pk) if live else online_payments_enabled_for(payment)
        # A charge can exist with no rail behind it (cash-only space, or the rail switched
        # off after the debt was raised). Refuse rather than mint a link the space cannot
        # honour; the member settles this one at the desk.
        if not allowed:
            # Returned directly, not raised: the handler below that converts provider
            # failures into a structured 503 only wraps the create_checkout_url call, so
            # raising here escaped it and DRF answered 500 for an ordinary cash-only
            # charge.
            return Response(
                {
                    "detail": gettext("Online payment is not available for this charge."),
                    "code": "payments_unavailable",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if live:
            return Response({"checkout_url": live})
        try:
            checkout_url = create_checkout_url(payment.pk, actor=request.user)
        except (PaymentSubjectCancelled, SourceMigrationGateError):
            raise
        except PaymentSettlementPending:
            return _settlement_pending()
        except PlatformRailLimitReached as exc:
            return Response({'detail': str(exc), 'code': PlatformRailLimitReached.code},
                            status=status.HTTP_409_CONFLICT)
        except PaymentRailConflict:
            return Response(
                {
                    'detail': gettext('The payment already uses a different online payment rail.'),
                    'code': 'payment_rail_conflict',
                },
                status=status.HTTP_409_CONFLICT,
            )
        except Exception as exc:
            log_provider_failure(logger, "payment_checkout_failed", exc, payment_id=payment.pk)
            return Response({"detail": gettext("Payments are temporarily unavailable."), "code": "payments_unavailable"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        if not checkout_url:
            raise NotFound()
        return Response({"checkout_url": checkout_url})
