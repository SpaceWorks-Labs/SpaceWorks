from django.conf import settings
from django.db import transaction
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics, serializers
from apps.core.input_bounds import MaxItemsValidator

from apps.accounts.models_social import PlatformSocialAuthSettings
from apps.accounts.reauthentication import require_recent_reauth
from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.admin_api import settings_audit
from apps.audit import services as audit
from apps.openapi_errors import errors


class PlatformSocialAuthSettingsSerializer(serializers.ModelSerializer):
    apple_private_key = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=8192
    )
    apple_private_key_set = serializers.BooleanField(read_only=True)
    github_client_secret = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=4096
    )
    github_client_secret_set = serializers.BooleanField(read_only=True)
    clear_github_client_secret = serializers.BooleanField(write_only=True, required=False)

    google_enabled = serializers.SerializerMethodField()
    apple_enabled = serializers.SerializerMethodField()
    github_enabled = serializers.SerializerMethodField()
    clerk_enabled = serializers.SerializerMethodField()

    def get_clerk_enabled(self, obj) -> bool:
        return self._login_methods().clerk_enabled

    def get_google_enabled(self, obj) -> bool:
        return self._login_methods().google_enabled

    def get_apple_enabled(self, obj) -> bool:
        return self._login_methods().apple_enabled

    def get_github_enabled(self, obj) -> bool:
        return self._login_methods().github_enabled

    def _login_methods(self):
        from apps.accounts.models_login_methods import PlatformLoginMethods

        if not hasattr(self, "_policy"):
            self._policy = PlatformLoginMethods.load()
        return self._policy

    class Meta:
        model = PlatformSocialAuthSettings
        fields = (
            "google_enabled", "apple_enabled", "github_enabled", "clerk_enabled",
            "google_web_client_id",
            "google_ios_client_id",
            "google_android_client_id",
            "apple_service_id",
            "apple_native_app_ids",
            "apple_team_id",
            "apple_key_id",
            "apple_private_key",
            "apple_private_key_set",
            "github_client_id",
            "github_client_secret",
            "github_client_secret_set",
            "clear_github_client_secret",
            "updated_at",
        )
        read_only_fields = ("apple_private_key_set", "github_client_secret_set", "updated_at")
        extra_kwargs = {"apple_native_app_ids": {"validators": [MaxItemsValidator(10)]}}

    def validate_apple_native_app_ids(self, value):
        if not isinstance(value, list) or len(value) > 10:
            raise serializers.ValidationError(gettext("Enter at most ten Apple app audiences."))
        cleaned = []
        for item in value:
            if not isinstance(item, str) or not 3 <= len(item.strip()) <= 255:
                raise serializers.ValidationError(gettext("Enter valid Apple app audiences."))
            cleaned.append(item.strip())
        return list(dict.fromkeys(cleaned))

    def validate(self, attrs):
        # The same refusal the /control/ form applies (`social_lockout`): clearing a
        # provider through the API must not strand accounts the form would protect.
        from apps.accounts.social_lockout import CONFIG_FIELDS, disabling_lockout_message

        stored = self.instance
        incoming = PlatformSocialAuthSettings(
            **{
                field: getattr(stored, field, "") if stored else ""
                for field in CONFIG_FIELDS
            }
        )
        for field in CONFIG_FIELDS:
            if field != "github_client_secret" and field in attrs:
                setattr(incoming, field, attrs[field])
        if attrs.get("clear_github_client_secret"):
            incoming.github_client_secret = ""
        elif attrs.get("github_client_secret"):
            incoming.set_github_client_secret(attrs["github_client_secret"])
        message = disabling_lockout_message(stored, incoming)
        if message:
            raise serializers.ValidationError(message)
        return attrs

    def update(self, instance, validated_data):
        private_key = validated_data.pop("apple_private_key", None)
        github_secret = validated_data.pop("github_client_secret", "")
        clear_github = validated_data.pop("clear_github_client_secret", False)
        # Re-read the singleton FOR UPDATE so a stale copy cannot overwrite a concurrent settings save.
        with transaction.atomic():
            instance = PlatformSocialAuthSettings.objects.select_for_update().get(pk=instance.pk)
            if clear_github:
                instance.set_github_client_secret("")
            elif github_secret:
                instance.set_github_client_secret(github_secret)
            if private_key is not None:
                instance.set_apple_private_key(private_key)
            for field, value in validated_data.items():
                setattr(instance, field, value)
            instance.save()
        return instance


@extend_schema_view(
    get=extend_schema(responses={200: PlatformSocialAuthSettingsSerializer, **errors(401, 403)}),
    patch=extend_schema(responses={200: PlatformSocialAuthSettingsSerializer, **errors(400, 401, 403)}),
)
@extend_schema(
    tags=["Platform"], summary="Retrieve or update platform social auth settings"
)
class PlatformSocialAuthSettingsView(generics.RetrieveUpdateAPIView):
    serializer_class = PlatformSocialAuthSettingsSerializer
    permission_classes = [IsActiveSuperAdmin]
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        if self.request.method == "PATCH" and getattr(settings, "PLATFORM_SETTINGS_REAUTH_REQUIRED", False):
            require_recent_reauth(self.request)
        return PlatformSocialAuthSettings.load()

    @transaction.atomic
    def perform_update(self, serializer):
        from apps.accounts.social_csp import clear_social_csp_cache

        serializer.instance = PlatformSocialAuthSettings.objects.select_for_update().get(pk=serializer.instance.pk)
        requested = set(serializer.validated_data)
        if serializer.validated_data.get("clear_github_client_secret"):
            requested.add("github_client_secret")
        elif not serializer.validated_data.get("github_client_secret"):
            requested.discard("github_client_secret")
        before = settings_audit.snapshot(serializer.instance, requested)
        instance = serializer.save()
        transaction.on_commit(clear_social_csp_cache)
        audit.record(
            self.request.user,
            "platform.social_auth_settings_updated",
            target=instance,
            meta={
                "changed_fields": settings_audit.changed_fields(before, instance, requested),
                "google_web_configured": bool(instance.google_web_client_id),
                "apple_web_configured": bool(instance.apple_service_id),
                "apple_private_key_set": instance.apple_private_key_set,
                "github_configured": bool(instance.github_client_id and instance.github_client_secret_set),
            },
        )
