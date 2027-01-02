from apps.core.input_bounds import FERNET_255_MAX_BYTES, MaxUtf8BytesValidator
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics, serializers
from django.db import transaction
from django.utils.translation import gettext_lazy

from apps.core.lock_order import lock_domain_parent
from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.admin_api import settings_audit
from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.audit import services as audit
from apps.integrations.models import PlatformEmailSettings
from apps.integrations.smtp_validation import require_password_for_smtp_host_change
from apps.openapi_errors import errors


from apps.integrations.email_provider_serializers import EmailProviderFields, validate_provider_update, apply_provider_update


class PlatformEmailSettingsSerializer(EmailProviderFields, serializers.ModelSerializer):
    from apps.integrations.notification_event_preferences import OperationalNoticeSettingsField
    operational_notices = OperationalNoticeSettingsField(required=False,
        help_text=gettext_lazy("Platform operational and governance templates, bounded failure timing and per-space optional summary recipients. Security confirmations and quota email defaults cannot be changed."))
    smtp_password = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True, max_length=FERNET_255_MAX_BYTES,
        validators=[MaxUtf8BytesValidator(FERNET_255_MAX_BYTES)],  # "fernet:" + token in a 255-char column
    )
    smtp_password_set = serializers.SerializerMethodField()

    class Meta:
        model = PlatformEmailSettings
        fields = (
            "id",
            "email_provider", "email_provider_config", "email_provider_configured",
            "smtp_host",
            "smtp_port",
            "smtp_username",
            "smtp_password",
            "smtp_password_set",
            "smtp_use_tls",
            "smtp_use_ssl",
            "from_email",
            "operational_notices",
            "updated_at",
        )
        read_only_fields = ("id", "smtp_password_set", "updated_at")

    def get_email_provider_configured(self, obj) -> bool:
        return super().get_email_provider_configured(obj)

    def get_smtp_password_set(self, obj) -> bool:
        return bool(obj.smtp_password)

    def validate_operational_notices(self, value):
        from django.core.exceptions import ValidationError
        from apps.integrations.operational_notice_settings import validate
        try:
            return validate(value)
        except ValidationError as exc:
            raise serializers.ValidationError(exc.messages) from None

    def validate(self, attrs):
        validate_provider_update(attrs, self.instance, tenant=False)
        return attrs

    def update(self, instance, validated_data):
        # Re-read the singleton FOR UPDATE so a stale copy cannot overwrite a concurrent settings save.
        with transaction.atomic():
            instance = lock_domain_parent((), PlatformEmailSettings.objects.all(), role="lock_only", tenant_field=None).get(pk=instance.pk)
            require_password_for_smtp_host_change(validated_data, instance)
            apply_provider_update(instance, validated_data)
            smtp_password = validated_data.pop("smtp_password", None)
            if smtp_password is not None:
                instance.set_smtp_password(smtp_password)
            for attr, value in validated_data.items():
                setattr(instance, attr, value)
            instance.save()
        return instance


@extend_schema_view(
    get=extend_schema(responses={200: PlatformEmailSettingsSerializer, **errors(401, 403)}),
    patch=extend_schema(
        description="Sending both email_provider and smtp_host as empty strings selects deployment configuration. "
                    "A saved secret is kept only for the server and provider it was typed for: a change of host, "
                    "port, user name, encryption or provider answers 400 smtp_password_required unless the secret "
                    "is sent again (empty removes it).",
        request=PlatformEmailSettingsSerializer,
        responses={
            200: PlatformEmailSettingsSerializer,
            **errors(400, 401, 403,
                     e400="Validation failed, including smtp_password_required on a mail server change with a saved password.",
                     e403="Superadmin access and recent reauthentication are required."),
        },
    ),
)
@extend_schema(
    tags=["Platform"],
    summary="Retrieve or update platform email settings",
)
class PlatformEmailSettingsView(RecentReauthenticationMixin, generics.RetrieveUpdateAPIView):
    serializer_class = PlatformEmailSettingsSerializer
    permission_classes = [IsActiveSuperAdmin]
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return PlatformEmailSettings.load()

    @transaction.atomic
    def perform_update(self, serializer):
        serializer.instance = lock_domain_parent((), PlatformEmailSettings.objects.all(), role="lock_only", tenant_field=None).get(pk=serializer.instance.pk)
        requested = set(serializer.validated_data)
        before = settings_audit.snapshot(serializer.instance, requested)
        instance = serializer.save()
        audit.record(
            self.request.user,
            "platform.email_settings_updated",
            target=instance,
            meta={"fields": settings_audit.changed_fields(before, instance, requested)},
        )

