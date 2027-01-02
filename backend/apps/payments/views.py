from django.utils.translation import gettext
import logging

from cryptography.fernet import InvalidToken
from django.core.exceptions import ImproperlyConfigured
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.makerspaces.lookup import get_makerspace_by_public_code
from apps.makerspaces.servability import is_servable
from apps.payments.models import MakerspacePaymentSettings
from apps.payments.providers import WebhookVerificationError, get_provider
from apps.payments.resolution import razorpay_source, stripe_keys_retained
from apps.payments.serializers import WebhookResponseSerializer
from apps.payments.services import apply_razorpay_webhook_event, apply_webhook_event
from apps.payments.stripe_client import (
    PaymentsUnavailable, StripeWebhookPayloadError, StripeWebhookSignatureError, construct_event,
)

logger = logging.getLogger(__name__)

#: Shared by both per-makerspace webhooks: same body shape, same three outcomes.
WEBHOOK_RESPONSES = {
    200: OpenApiResponse(WebhookResponseSerializer, description="Verified event acknowledged (acted on or deliberately ignored)."),
    400: OpenApiResponse(WebhookResponseSerializer, description="Invalid signature, payload, unknown makerspace or missing configuration (one identical refusal, decision 1129(d)). Malformed Stripe envelopes return code invalid_payload."),
}


class StripeWebhookView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    # Signature-verified provider callback: exempt from the deployment baseline (336c), a 429
    # would only make the provider retry and delay settlement/delivery state.
    throttle_classes = []

    @extend_schema(tags=["Payments"], summary="Receive a makerspace Stripe webhook", description="Verifies the Stripe signature using request.body and the addressed makerspace's webhook secret before applying an idempotent event.", auth=[], request=None, responses=WEBHOOK_RESPONSES)
    def post(self, request, public_code):
        # The public code only addresses the tenant; its unchanged per-space secret
        # authenticates the callback. An archived row must remain addressable because
        # the provider has already taken the money and ProcessedStripeEvent keeps
        # settlement idempotent, while a purged row still misses this lookup naturally.
        makerspace = get_makerspace_by_public_code(public_code, allow_archived=True)
        if makerspace is None or not is_servable(makerspace, allow_archived=True):
            logger.warning("stripe_webhook_unknown_makerspace", extra={"public_code": public_code})
            return Response({"detail": gettext("Invalid Stripe webhook signature.")}, status=status.HTTP_400_BAD_REQUEST)  # decision 1129(d)
        payment_settings = MakerspacePaymentSettings.for_makerspace(makerspace)
        # Retained Stripe keys authenticate late captures, refunds and disputes even after the
        # space switches its new collections to Razorpay (PAY-REVIEW 0.12.0; the mirror of
        # RazorpayWebhookView). Gating on the selection-aware `raw_credentials_configured`
        # answered 400 to every such event, so a pending Stripe refund never settled.
        if not stripe_keys_retained(payment_settings):
            logger.warning("stripe_webhook_unconfigured", extra={"makerspace_id": makerspace.id})
            return Response({"detail": gettext("Invalid Stripe webhook signature.")}, status=status.HTTP_400_BAD_REQUEST)
        try:
            event = construct_event(request.body, request.headers.get("Stripe-Signature", ""), payment_settings.get_stripe_webhook_secret())
        except StripeWebhookPayloadError:
            logger.warning("stripe_webhook_rejected", extra={
                "makerspace_id": makerspace.id, "error_code": "invalid_payload"})
            return Response({"detail": gettext("Invalid Stripe webhook signature."), "code": "invalid_payload"},
                            status=status.HTTP_400_BAD_REQUEST)
        except (
            StripeWebhookSignatureError,
            PaymentsUnavailable,
            ImproperlyConfigured,
            InvalidToken,
            ValueError,
        ):
            logger.warning("stripe_webhook_rejected", extra={"makerspace_id": makerspace.id})
            return Response({"detail": gettext("Invalid Stripe webhook signature.")}, status=status.HTTP_400_BAD_REQUEST)
        apply_webhook_event(
            makerspace, event, provider="raw"
        )
        return Response({"detail": gettext("Verified.")}, status=status.HTTP_200_OK)


class RazorpayWebhookView(APIView):
    """Verify a Razorpay signature over the RAW body, then settle idempotently.

    Deliberately mirrors StripeWebhookView rather than sharing a base class: the two
    endpoints are separately addressable in each vendor's dashboard, and a shared view
    that dispatched on a body field would decide which secret to verify against using
    data from the very request it has not verified yet.

    Like the Stripe endpoint it settles regardless of the live capability toggle -- a
    real charge must never be stranded because someone unticked a feature between
    checkout and callback. It is also NOT gated by the `payments` module for the same
    reason: uninstalling stops new charges, it does not abandon money already taken.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    # Signature-verified provider callback: exempt from the deployment baseline (336c), a 429
    # would only make the provider retry and delay settlement/delivery state.
    throttle_classes = []

    @extend_schema(
        tags=["Payments"],
        summary="Receive a makerspace Razorpay webhook",
        description=(
            "Verifies the X-Razorpay-Signature HMAC over request.body using the "
            "addressed makerspace's webhook secret before applying an idempotent event."
        ),
        auth=[],
        request=None,
        responses=WEBHOOK_RESPONSES,
    )
    def post(self, request, public_code):
        # The public code only addresses the tenant; its unchanged per-space secret
        # authenticates the callback. An archived row must remain addressable because
        # the provider has already taken the money and ProcessedStripeEvent keeps
        # settlement idempotent, while a purged row still misses this lookup naturally.
        makerspace = get_makerspace_by_public_code(public_code, allow_archived=True)
        if makerspace is None or not is_servable(makerspace, allow_archived=True):
            logger.warning("razorpay_webhook_unknown_makerspace", extra={"public_code": public_code})
            return Response({"detail": gettext("Invalid Razorpay webhook signature.")}, status=status.HTTP_400_BAD_REQUEST)  # decision 1129(d)
        settings_row = MakerspacePaymentSettings.for_makerspace(makerspace)
        # Retained Razorpay credentials authenticate late captures even after the
        # space switches its new collections to Stripe.
        source = razorpay_source(settings_row)
        if source is None:
            logger.warning("razorpay_webhook_unconfigured", extra={"makerspace_id": makerspace.id})
            return Response({"detail": gettext("Invalid Razorpay webhook signature.")}, status=status.HTTP_400_BAD_REQUEST)
        try:
            event = get_provider("razorpay").verify_webhook(
                source, payload=request.body, headers=request.headers
            )
        except (WebhookVerificationError, ImproperlyConfigured, InvalidToken, ValueError):
            logger.warning("razorpay_webhook_rejected", extra={"makerspace_id": makerspace.id})
            return Response(
                {"detail": gettext("Invalid Razorpay webhook signature.")},
                status=status.HTTP_400_BAD_REQUEST,
            )
        apply_razorpay_webhook_event(makerspace, event)
        # 200 even for an event we chose not to act on: Razorpay retries a non-2xx, and
        # retrying an event that is correctly ignored achieves nothing but load.
        return Response({"detail": gettext("Verified.")}, status=status.HTTP_200_OK)
