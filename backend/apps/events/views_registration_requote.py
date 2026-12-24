"""Quote a registration again after a currency change."""

from decimal import Decimal

from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.accounts import rbac
from apps.admin_api.serializers_payment_summary import scoped_payment_context
from apps.events.event_permissions import MANAGE_REGISTRATIONS
from apps.events.quote_currency import space_currency
from apps.events.serializers_admin import EventRegistrationAdminSerializer
from apps.events.services_requote import requote_registration
from apps.events.views_admin_events import _manageable_registration
from apps.events.views_admin_registrations import _RegistrationActionView
from apps.events.registration_view_errors import REGISTRATION_ACTION_ERRORS
from apps.payments.models import Payment
from apps.payments.money import quantize_money


class RequoteSerializer(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=13, decimal_places=3, min_value=Decimal("0"))


class EventRegistrationRequoteView(_RegistrationActionView):
    @extend_schema(tags=["Admin events"], summary="Quote a registration again in the current currency",
                   description="For a price quoted before the space changed currency (decision 2268).",
                   request=RequoteSerializer,
                   responses={200: EventRegistrationAdminSerializer, **REGISTRATION_ACTION_ERRORS})
    def post(self, request, pk):
        registration = _manageable_registration(request.user, pk, MANAGE_REGISTRATIONS)
        payload = RequoteSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        amount = payload.validated_data["amount"]
        if amount != quantize_money(amount, space_currency(registration.event.makerspace)):
            raise serializers.ValidationError(
                {"amount": gettext("Enter an amount that can be paid exactly in this currency.")})
        registration = requote_registration(registration, actor=request.user, amount=amount)
        context = scoped_payment_context(
            request.user, rbac.Action.MANAGE_EVENTS, Payment.SubjectType.EVENT_REGISTRATION, [registration.pk])
        return Response(EventRegistrationAdminSerializer(registration, context=context).data)
