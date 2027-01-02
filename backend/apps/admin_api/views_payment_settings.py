from django.utils.translation import gettext
from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from apps.accounts import rbac
from apps.accounts.reauthentication import require_recent_reauth
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.admin_api.request_parsing import require_object
from apps.admin_api.serializers_payments import (
    MakerspacePaymentSettingsSerializer,
    PaymentProviderConflictSerializer,
    PaymentSettingsErrorSerializer,
    StripeConnectOnboardingSerializer,
)
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.domain_verification import hosts_other_spaces
from apps.makerspaces.guards import module_off, require_module
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.servability import servable_queryset
from apps.payments import closed_sessions
from apps.payments.connect import create_onboarding
from apps.payments.credential_validation import MAKERSPACE_CREDENTIAL_FIELDS
from apps.payments.models import MakerspacePaymentSettings
from apps.payments.stripe_client import PaymentsUnavailable


class MakerspacePaymentSettingsView(APIView):
    permission_classes = [IsActiveStaff]
    http_method_names = ["get", "patch", "head", "options"]

    def _makerspace(self, request, makerspace_id):
        return gate_local_action(  # 593: local staff without MANAGE_MAKERSPACE get 403
            request.user, rbac.Action.MANAGE_MAKERSPACE, servable_queryset(), field="id", pk=makerspace_id,
        )

    @extend_schema(
        tags=["Admin payment settings"],
        summary="Retrieve makerspace payment settings",
        responses={
            200: MakerspacePaymentSettingsSerializer,
            401: PaymentSettingsErrorSerializer,
            403: OpenApiResponse(PaymentSettingsErrorSerializer, description="Permission denied."),
            404: PaymentSettingsErrorSerializer,
        },
    )
    def get(self, request, makerspace_id):
        makerspace = self._makerspace(request, makerspace_id)
        payment_settings = MakerspacePaymentSettings.for_makerspace(makerspace)
        return Response(MakerspacePaymentSettingsSerializer(
            payment_settings, context={"request": request},
        ).data)

    @extend_schema(
        tags=["Admin payment settings"],
        summary="Update makerspace payment settings",
        request=MakerspacePaymentSettingsSerializer,
        responses={
            200: MakerspacePaymentSettingsSerializer,
            400: OpenApiResponse(
                OpenApiTypes.OBJECT,
                description="Field errors, including credential changes blocked by live hosted or native collections.",
            ),
            401: PaymentSettingsErrorSerializer,
            403: OpenApiResponse(
                PaymentSettingsErrorSerializer,
                description="Permission denied, or recent_reauth_required for provider/credential writes.",
            ),
            404: PaymentSettingsErrorSerializer,
            409: OpenApiResponse(
                PaymentProviderConflictSerializer,
                description="payment_provider_conflict: settle or close pending collections on the other provider first. "
                            "currency_change_confirmation_required: prices are stored; send confirm_reprice.",
            ),
        },
    )
    def patch(self, request, makerspace_id):
        makerspace = self._makerspace(request, makerspace_id)
        # Decision 2242: prices, deposits, late fees and the currency belong to the whole space.
        require_space_wide(request.user, makerspace.pk, rbac.Action.MANAGE_MAKERSPACE)
        data = require_object(request.data, "non_field_errors")
        if any(field in data for field in ("provider", *MAKERSPACE_CREDENTIAL_FIELDS)):
            # The provider and its credentials are the online rail; loan rules and the
            # currency on this row stay editable while `payments` is off (#95).
            if not module_enabled(makerspace, "payments"):
                raise module_off("payments")
            require_recent_reauth(request)
        # Preserve lazy default initialization even when the PATCH is invalid.
        # Requested changes and their audit entry still commit together below.
        with transaction.atomic():
            lock_makerspaces((makerspace.pk,), role="write", serialize=True)
            payment_settings, _ = MakerspacePaymentSettings.objects.get_or_create(makerspace=makerspace)
        closed_sessions.release("raw", payment_settings, data, makerspace.pk)  # asks Stripe before any lock
        with transaction.atomic():
            serializer = MakerspacePaymentSettingsSerializer(
                payment_settings, data=request.data, partial=True,
                context={"request": request},
            )
            serializer.is_valid(raise_exception=True)
            updated = serializer.save()
            audit.record(
                request.user,
                "payments.settings_updated",
                makerspace=makerspace,
                target=updated,
                meta={"fields": sorted(serializer.validated_data), "provider": updated.provider},
            )
        return Response(MakerspacePaymentSettingsSerializer(
            updated, context={"request": request},
        ).data)


class StripeConnectOnboardingView(APIView):
    permission_classes = [IsActiveStaff]
    http_method_names = ["post", "options"]

    @extend_schema(
        tags=["Admin payment settings"],
        summary="Start Stripe Connect onboarding",
        request=None,
        responses={
            200: StripeConnectOnboardingSerializer,
            403: OpenApiResponse(PaymentSettingsErrorSerializer,
                                 description="Permission denied, or recent_reauth_required."),
            404: PaymentSettingsErrorSerializer,
            503: PaymentSettingsErrorSerializer,
        },
    )
    def post(self, request, makerspace_id):
        if not hosts_other_spaces():
            raise NotFound()
        makerspace = gate_local_action(
            request.user, rbac.Action.MANAGE_MAKERSPACE, servable_queryset(),
            field="id", pk=makerspace_id,
            before=lambda space_id: require_module(space_id, "payments"),
        )
        require_module(makerspace, "payments")
        require_space_wide(request.user, makerspace.pk, rbac.Action.MANAGE_MAKERSPACE)
        require_recent_reauth(request)  # decision 2369: it chooses the account the money goes to
        try:
            authorize_url = create_onboarding(makerspace, request.user)
        except PaymentsUnavailable:
            return Response(
                {"detail": gettext("Stripe Connect is unavailable.")},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({"authorize_url": authorize_url})
