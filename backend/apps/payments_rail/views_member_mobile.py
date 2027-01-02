import logging

from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.views_device import IsDeviceAccessToken
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_module
from apps.makerspaces.origin_scope_own_charges import require_native_charge_selection
from apps.payments import stripe_client
from apps.payments.availability import online_payments_enabled_for
from apps.payments.checkout_subject import PaymentSubjectCancelled, require_payable_subject
from apps.payments.member_scope import member_payment_queryset
from apps.payments.models import Payment
from apps.payments.providers import PaymentsUnavailable as ProviderPaymentsUnavailable
from apps.payments.serializers_mobile import MobilePaymentIntentResponseSerializer
from apps.payments.checkout_coordination import PlatformRailLimitReached
from apps.payments.services import PaymentRailConflict, PaymentSettlementPending
from apps.payments.services_mobile import create_mobile_intent
from apps.payments_rail.failure_log import log_provider_failure
from apps.space_controls.write_policy import ARCHIVED_SETTLEMENT, permitted
from apps.tenant_migration.gate_errors import SourceMigrationGateError

logger = logging.getLogger(__name__)


class MemberMobilePaymentIntentView(APIView):
    permission_classes = [IsDeviceAccessToken]

    @extend_schema(
        tags=['Payments'],
        summary='Create or retrieve a native mobile payment intent',
        description=(
            'Requires an attested device token and ownership of a pending charge in the '
            'selected makerspace. Returns vendor=stripe PaymentSheet parameters or '
            'vendor=razorpay native Order parameters. An existing hosted checkout '
            'returns payment_rail_conflict (409); a disabled payments module returns 404 module_disabled; '
            'a cancelled registration, event or booking returns payment_subject_cancelled (409); '
            'an enabled but unavailable payment provider returns 503.'
        ),
        request=None,
        responses={
            200: MobilePaymentIntentResponseSerializer,
            401: OpenApiResponse(ErrorSerializer),
            403: OpenApiResponse(ErrorSerializer),
            404: OpenApiResponse(ErrorSerializer),
            409: OpenApiResponse(ErrorSerializer),
            503: OpenApiResponse(ErrorSerializer),
        },
    )
    def post(self, request, makerspace_id, payment_id):
        # The selection is the path's space, by membership or (decision 354) by owning a charge here.
        require_native_charge_selection(request, makerspace_id)
        # Same scope as the web surfaces: an event charge raised by a partner host is
        # payable from the member area the member reached it through, or the charge exists
        # with no way to settle it.
        payment = member_payment_queryset(request.user, makerspace_id).filter(
            pk=payment_id,
            status=Payment.Status.PENDING,
        ).first()
        if payment is None:
            raise NotFound()
        require_module(payment.makerspace, "payments")
        require_payable_subject(payment)
        # Same rule as the web checkout: a debt with no live rail behind it is settled at
        # the desk, not by minting a native intent the space cannot capture.
        if not online_payments_enabled_for(payment):
            # Same reason as the web surface: the structured 503 handler below wraps only
            # the intent call, so raising here would surface as a 500.
            return Response(
                {
                    'detail': gettext('Online payment is not available for this charge.'),
                    'code': 'payments_unavailable',
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        try:
            # As on the web checkout: a debt stays payable after the space is archived.
            with permitted({ARCHIVED_SETTLEMENT}):
                payload = create_mobile_intent(payment.pk, actor=request.user)
        except Payment.DoesNotExist as exc:
            raise NotFound() from exc
        except (PaymentSubjectCancelled, SourceMigrationGateError):
            raise
        except PaymentSettlementPending:
            return Response(
                {
                    'detail': gettext('Your offline payment of this charge is waiting for staff to confirm it.'),
                    'code': PaymentSettlementPending.code,
                },
                status=status.HTTP_409_CONFLICT,
            )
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
        except (stripe_client.PaymentsUnavailable, ProviderPaymentsUnavailable) as exc:
            log_provider_failure(logger, "native_payment_intent_failed", exc, payment_id=payment.pk)
            return Response(
                {
                    'detail': gettext('Payments are temporarily unavailable.'),
                    'code': 'payments_unavailable',
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except Exception as exc:
            log_provider_failure(logger, "native_payment_intent_failed", exc, payment_id=payment.pk)
            # Provider/network failures must not escape into an owning workflow
            # or reveal Stripe diagnostics to the native client.
            return Response(
                {
                    'detail': gettext('Payments are temporarily unavailable.'),
                    'code': 'payments_unavailable',
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(payload)
