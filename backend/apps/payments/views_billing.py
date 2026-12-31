"""Staff policy belongs to the core ledger, independently of provider settings."""

from django.utils.translation import gettext
from django.db import transaction
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.lock_order import lock_makerspace_rows
from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.audit import services as audit
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.servability import servable_queryset
from apps.payments import account_change_notice
from apps.payments.models import MakerspaceBillingSettings
from apps.payments.schemas_billing import BILLING_POLICY_ERROR
from apps.core.input_bounds import MaxItemsValidator


class BillingSettingsSerializer(serializers.ModelSerializer):
    account_codes = serializers.JSONField(required=False, validators=[MaxItemsValidator(100)])
    reminder_days_before = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=365), max_length=20)
    reminder_days_after = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=365), max_length=20)
    max_reminders = serializers.IntegerField(min_value=0, max_value=20)

    class Meta:
        model = MakerspaceBillingSettings
        fields = ("payment_terms_days", "reminder_days_before", "reminder_days_after", "max_reminders",
                  "number_prefix", "bill_prefix", "payment_instructions", "legal_name", "address", "tax_id", "footer", "account_codes",
                  "upi_vpa", "upi_payee_name")

    def validate_upi_vpa(self, value):
        """Lane L5: the UPI ID the QR pays (blank = no QR). Shown only with billing.offline_claims."""
        from apps.payments.upi import UpiError, validate_vpa
        if not value:
            return ""
        try:
            return validate_vpa(value)
        except UpiError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_account_codes(self, value):
        from django.core.exceptions import ValidationError
        from apps.payments.models_billing import validate_account_codes
        try:
            validate_account_codes(value)
        except ValidationError as exc:
            raise serializers.ValidationError(exc.messages)
        return value

    def validate_number_prefix(self, value):
        if any(ord(char) < 32 or ord(char) == 127 or char in "/\\" for char in value):
            raise serializers.ValidationError(gettext("Use a prefix without control characters or slashes."))
        return value

    validate_bill_prefix = validate_number_prefix

    def validate(self, attrs):
        number_prefix = attrs.get("number_prefix", getattr(self.instance, "number_prefix", ""))
        bill_prefix = attrs.get("bill_prefix", getattr(self.instance, "bill_prefix", "BILL-"))
        if number_prefix == bill_prefix:
            raise serializers.ValidationError({"bill_prefix": gettext("Bill and receipt prefixes must differ.")})
        for name in ("reminder_days_before", "reminder_days_after"):
            if name in attrs and len(attrs[name]) != len(set(attrs[name])):
                raise serializers.ValidationError({name: gettext("Reminder days must be distinct.")})
        return attrs


ERRORS = {code: OpenApiResponse(ErrorSerializer) for code in (400, 401, 403, 404)}
ERRORS[400] = OpenApiResponse(BILLING_POLICY_ERROR, description="Invalid billing policy fields.")


class BillingSettingsView(APIView):
    permission_classes = [IsActiveStaff]

    def _space(self, request, makerspace_id):
        return gate_local_action(  # 593: local staff without MANAGE_MAKERSPACE get 403
            request.user, rbac.Action.MANAGE_MAKERSPACE, servable_queryset(), field="pk", pk=makerspace_id)

    @extend_schema(tags=["Payments"], summary="Read billing, receipt and accounting policy",
                   description="Requires manage_makerspace. No payments module or credentials required; billing.reminders is a separate opt-in.",
                   responses={200: BillingSettingsSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space = self._space(request, makerspace_id)
        policy = rbac.scope_by_action(
            request.user, rbac.Action.MANAGE_MAKERSPACE, MakerspaceBillingSettings.objects.all(),
        ).filter(makerspace=space).first()
        return Response(BillingSettingsSerializer(policy or MakerspaceBillingSettings(makerspace=space)).data)

    @extend_schema(tags=["Payments"], summary="Change billing, receipt and accounting policy",
                   description="Requires manage_makerspace. Terms apply only to new charges. Reminders require billing.reminders, notifications and email; no online rail required. A role limited to one unit is refused (403 unit_scope_forbids).",
                   request=BillingSettingsSerializer, responses={200: BillingSettingsSerializer, **ERRORS})
    @transaction.atomic
    def patch(self, request, makerspace_id):
        space = self._space(request, makerspace_id)
        require_space_wide(request.user, space.pk, rbac.Action.MANAGE_MAKERSPACE)  # decision 2321: where money goes
        # Lock the always-present tenant before get_or_create serializes first writes.
        spaces = rbac.scope_by_action(request.user, rbac.Action.MANAGE_MAKERSPACE, servable_queryset(), field="pk")
        space = lock_makerspace_rows((space.pk,), role="write", rows=spaces).get()
        policy, _ = rbac.scope_by_action(
            request.user, rbac.Action.MANAGE_MAKERSPACE, MakerspaceBillingSettings.objects.all(),
        ).get_or_create(makerspace=space)
        serializer = BillingSettingsSerializer(policy, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        before = account_change_notice.billing_snapshot(policy)
        serializer.save()
        account_change_notice.billing_saved(before, policy, request.user)
        audit.record(request.user, "payment.billing_policy_updated", makerspace=space,
                     target=space, meta={"fields": sorted(serializer.validated_data)})
        return Response(serializer.data)
