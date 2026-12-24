from hashlib import sha256
import json

from django.utils.translation import gettext
from apps.core.input_bounds import FERNET_200_MAX_BYTES, MaxItemsValidator, MaxUtf8BytesValidator
from apps.integrations.email_provider_serializers import EmailProviderFields
from apps.admin_api.serializers_space_email import SpaceEmailSenderFields
from apps.admin_api.serializers_theme import ThemeConfigField
from rest_framework import serializers
from rest_framework.exceptions import APIException

from config.locale_registry import django_languages

from apps.admin_api.serializers_makerspace_aux import (
    MakerspaceSwitcherSerializer,
    ReturnPolicySerializer,
    StaffLimitedField,
)
from apps.admin_api.serializers_makerspace_mutations import (
    MakerspaceMutationMixin,
)
from apps.admin_api.serializers_makerspace_validation import (
    MakerspaceValidationMixin,
)
from apps.makerspaces.models import Makerspace
from apps.makerspaces.opening_hours_schema import OpeningHoursField
from apps.makerspaces.reminder_policy import validate_reminder_lead_hours
from apps.admin_api.serializers_creation_setup import MakerspaceCreationSetupSerializer, CreationInviteDeliverySerializer


class FeaturesChanged(APIException):
    status_code = 409


class MakerspaceSerializer(
    MakerspaceValidationMixin,
    MakerspaceMutationMixin,
    EmailProviderFields,
    SpaceEmailSenderFields,
    serializers.ModelSerializer,
):
    def get_email_provider_configured(self, obj) -> bool:
        return super().get_email_provider_configured(obj)

    def validate_creation_setup(self, value):
        if self.instance is not None:
            raise serializers.ValidationError(gettext("Use setup only when creating a makerspace."))
        return value

    def validate(self, attrs):
        self.staff_limits_confirmed = attrs.pop("confirm_staff_limits", False)
        self._apply_feature_delta(attrs)
        attrs = super().validate(attrs)
        fields = ("organization_id", "organization_name")
        supplied = [field for field in fields if field in attrs]
        if self.instance is not None:
            if supplied:
                raise serializers.ValidationError({
                    field: "Choose an owner organization only when creating a makerspace."
                    for field in supplied
                })
        elif len(supplied) != 1:
            raise serializers.ValidationError({
                field: "Provide exactly one of organization_id or organization_name."
                for field in fields
            })
        return attrs

    def get_features_version(self, obj) -> str:
        configuration = [sorted(obj.enabled_features or []), sorted(obj.enabled_modules or [])]
        return sha256(json.dumps(configuration).encode()).hexdigest()

    def _apply_feature_delta(self, attrs):
        add = attrs.pop("enabled_features_add", None)
        remove = attrs.pop("enabled_features_remove", None)
        expected = attrs.pop("expected_features_version", None)
        if add is None and remove is None and expected is None:
            return
        if self.instance is None or expected is None or (add is None and remove is None) or "enabled_features" in attrs:
            raise serializers.ValidationError(gettext("Send a feature change and its version together, without a full feature list."))
        if self.get_features_version(self.instance) != expected:
            raise FeaturesChanged({"code": "stale_version", "detail": gettext("Features changed. Reload before trying again.")})
        added, removed = set(add or ()), set(remove or ())
        if added & removed:
            raise serializers.ValidationError(gettext("A feature cannot be enabled and disabled in the same change."))
        attrs["enabled_features"] = sorted((set(self.instance.enabled_features or []) | added) - removed)

    features_version = serializers.SerializerMethodField()
    expected_features_version = serializers.RegexField(r"\A[0-9a-f]{64}\Z", required=False, write_only=True)
    enabled_features_add = serializers.ListField(child=serializers.CharField(max_length=100), required=False, write_only=True, max_length=1000)
    enabled_features_remove = serializers.ListField(child=serializers.CharField(max_length=100), required=False, write_only=True, max_length=1000)

    organization_id = serializers.IntegerField(
        required=False, write_only=True, min_value=1,
        help_text="Existing active owner organization ID. On create, supply this or organization_name, exactly one; refused on update.",
    )
    organization_name = serializers.CharField(
        required=False, write_only=True, max_length=200,
        help_text="Create a new owner organization with this name. On create, supply this or organization_id, exactly one; refused on update.",
    )
    install_profile_id = serializers.IntegerField(required=False, write_only=True, min_value=1)
    creation_setup = MakerspaceCreationSetupSerializer(required=False, write_only=True)
    creation_invitation = CreationInviteDeliverySerializer(read_only=True, allow_null=True)
    theme_config = ThemeConfigField(required=False)
    opening_hours = OpeningHoursField(read_only=True)
    event_reminder_lead_hours = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=8760),
        max_length=100, required=False, validators=[validate_reminder_lead_hours],
    )
    booking_reminder_lead_hours = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=8760),
        max_length=100, required=False, validators=[validate_reminder_lead_hours],
    )
    resource_limit_overrides = serializers.JSONField(required=False, validators=[MaxItemsValidator(100)])  # KNOWN_LIMIT_KEYS is about 60
    default_locale = serializers.ChoiceField(
        choices=django_languages(), required=False,
        help_text="The language shared output and members without a preference use (phase 8 i18n).",
    )
    frontend_domain = serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=255)
    confirm_staff_limits = serializers.BooleanField(
        required=False, write_only=True,
        help_text="Set true once a person agreed that the staff limited to a unit or grouping will see every member (decision 2200).",
    )
    telegram_bot_token = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        max_length=FERNET_200_MAX_BYTES,
        validators=[MaxUtf8BytesValidator(FERNET_200_MAX_BYTES)],
    )
    smtp_password = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        max_length=FERNET_200_MAX_BYTES,
        validators=[MaxUtf8BytesValidator(FERNET_200_MAX_BYTES)],
    )
    telegram_bot_token_set = serializers.SerializerMethodField()
    smtp_password_set = serializers.SerializerMethodField()
    slack_webhook_url = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=2048
    )
    mattermost_webhook_url = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=2048
    )
    discord_webhook_url = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=2048
    )
    slack_webhook_url_set = serializers.SerializerMethodField()
    mattermost_webhook_url_set = serializers.SerializerMethodField()
    discord_webhook_url_set = serializers.SerializerMethodField()
    logo_url = serializers.SerializerMethodField()
    cover_image_url = serializers.SerializerMethodField()
    domain_verification_record = serializers.SerializerMethodField()
    passkey_only_accounts = serializers.SerializerMethodField()
    platform_hosting = serializers.SerializerMethodField()
    is_platform_subdomain = serializers.SerializerMethodField()
    public_display_name = serializers.CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        max_length=200,
        trim_whitespace=True,
    )
    enabled_modules = serializers.SerializerMethodField()
    request_access = serializers.SerializerMethodField()
    space_noun = serializers.SerializerMethodField(
        help_text="Wording key for the UI: makerspace or organization (follows kind).")
    unavailable_apps = serializers.SerializerMethodField()
    staff_limited = StaffLimitedField()

    def get_space_noun(self, obj) -> str:
        from apps.makerspaces.space_kind import space_noun
        return space_noun(obj)

    def get_request_access(self, obj) -> str:
        from apps.makerspaces.request_access import effective_policy
        return effective_policy(obj)

    class Meta:
        model = Makerspace
        fields = [
            "organization_id", "organization_name", "kind", "space_noun",
            "creation_setup", "creation_invitation",
            "install_profile_id", "staff_limited",
            "id",
            "name",
            "public_code",
            "slug",
            "location",
            "timezone",
            "default_locale",
            "country",
            "opening_hours",
            "map_url", "accessibility_notes",
            "geofence_latitude",
            "geofence_longitude",
            "geofence_radius_m",
            "geofence_enabled",
            "public_inventory_enabled",
            "public_site_enabled",
            "public_landing_page",
            "public_stats_enabled",
            "public_stats_show_holder_names",
            "public_print_status_lookup_policy",
            "membership_policy",
            "membership_dues_amount",
            "referrals_enabled",
            "lapsed_members_cannot_borrow",
            "request_access",
            "filament_low_stock_threshold_grams",
            "staff_notifications_enabled",
            "booking_requester_notifications_enabled",
            "event_default_registration_audience",
            "event_reminder_lead_hours",
            "booking_reminder_lead_hours",
            "logo_key",
            "logo_url",
            "cover_image_key",
            "cover_image_url",
            "frontend_domain",
            "frontend_domain_status",
            "domain_verified_at",
            "domain_verification_token",
            "domain_verification_record",
            "passkey_only_accounts",
            "platform_hosting",
            "is_platform_subdomain",
            "hidden_from_central_directory",
            "public_api_key",
            "cors_allowed_origins",
            "enabled_modules",
            "unavailable_apps",
            "resource_limit_overrides",
            "enabled_features",
            "features_version", "expected_features_version", "enabled_features_add", "enabled_features_remove", "confirm_staff_limits",
            "theme_config",
            "branding_config",
            "public_display_name",
            "telegram_group_chat_id",
            "telegram_bot_token",
            "telegram_bot_token_set",
            "email_provider", "email_provider_config", "email_provider_configured",
            "smtp_host",
            "smtp_port",
            "smtp_username",
            "smtp_password",
            "smtp_password_set",
            "smtp_use_tls",
            "smtp_use_ssl",
            "smtp_from_email",
            "email_from_name",
            "email_reply_to",
            "smtp_verified",
            "smtp_verified_at",
            "slack_webhook_url",
            "slack_webhook_url_set",
            "mattermost_webhook_url",
            "mattermost_webhook_url_set",
            "discord_webhook_url",
            "discord_webhook_url_set",
            "default_loan_days",
            "presence_preset_minutes",
            "created_at",
            "updated_at",
        ]
        extra_kwargs = {"presence_preset_minutes": {"validators": [MaxItemsValidator(10)]},
                        "enabled_features": {"validators": [MaxItemsValidator(1000)]}}  # one key per switch; far above the registry
        read_only_fields = [
            "space_noun",
            "timezone", "country", "opening_hours",
            "id",
            "public_api_key",
            # Derived from the active API clients' allowed origins
            # (`apiclients.services.sync_makerspace_origins`), each of which passed the
            # exact-origin boundary. Writable here it was a raw JSONField any
            # manage_makerspace holder could fill with anything, straight into the
            # public-origin allowlist, until the next client sync overwrote it.
            "cors_allowed_origins",
            "logo_key",
            "logo_url",
            "cover_image_key",
            "cover_image_url",
            "frontend_domain_status",
            "domain_verified_at",
            "domain_verification_token",
            "domain_verification_record",
            "passkey_only_accounts",
            "platform_hosting",
            "is_platform_subdomain",
            "telegram_bot_token_set",
            "smtp_password_set",
            "smtp_verified_at",
            "slack_webhook_url_set",
            "mattermost_webhook_url_set",
            "discord_webhook_url_set",
            "branding_config",
            "enabled_modules",
            "unavailable_apps",
            "created_at",
            "updated_at",
        ]
