from django.utils.translation import gettext
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.reauthentication_permissions import require_secret_step_up
from apps.core.lock_order import lock_makerspace
from apps.integrations.smtp_validation import require_password_for_smtp_host_change
from apps.accounts.models import User
from apps.makerspaces import domain_verification
from apps.makerspaces.models import (
    Makerspace,
    default_branding_config,
)


HIDDEN_MODULE, HIDDEN_KEY = "public_site", "hidden_from_central_directory"
INTEGRATION_SECRET_FIELDS = (
    "telegram_bot_token", "smtp_password", "slack_webhook_url", "mattermost_webhook_url", "discord_webhook_url",
)


def _pop_integration_secrets(values):
    return {field: values.pop(field) for field in INTEGRATION_SECRET_FIELDS if field in values}


def _set_integration_secrets(instance, values):
    for field, value in values.items():
        getattr(instance, f"set_{field}")(value)


class MakerspaceMutationMixin:
    def _validate_event_default(self, instance, values, previous=None):
        audience = values.get("event_default_registration_audience")
        if audience == "members" and previous != "members":
            # Decision 2150: without the membership module nobody can register as a member, so `members` is
            # refused as the new default (a stored value still saves untouched), like `refuse_members_audience`.
            from apps.events.audience_default import CODE
            from apps.makerspaces.platform import module_enabled
            if not module_enabled(instance, "membership"):
                raise serializers.ValidationError({"event_default_registration_audience": [gettext(
                    "Membership is off in this space, so nobody can register as a member. Choose another audience.")],
                    "code": CODE})
        if audience == "participating_organizations":
            from apps.makerspaces.platform import feature_enabled
            if not feature_enabled(instance, "events.organization_audience"):
                raise serializers.ValidationError({"event_default_registration_audience": gettext("Enable organization audience first.")})

    @transaction.atomic
    def create(self, validated_data):
        require_secret_step_up(self.context.get("request"), validated_data)
        organization_id = validated_data.pop("organization_id", None)
        organization_name = validated_data.pop("organization_name", None)
        setup = validated_data.pop("creation_setup", None)
        install_profile_id = validated_data.pop("install_profile_id", None)
        public_display_name = validated_data.pop("public_display_name", None)
        if public_display_name is not None:
            branding = default_branding_config()
            branding["display_name"] = public_display_name
            validated_data["branding_config"] = branding
        provider_values = {key: validated_data.pop(key) for key in ("email_provider", "email_provider_config") if key in validated_data}
        secrets = _pop_integration_secrets(validated_data)
        instance = super().create(validated_data)
        # The setup steps below lock the space again. Take its fence and row once, in order, before the first update.
        lock_makerspace(instance.pk, role="write", no_key=True)
        from apps.integrations.email_provider_serializers import apply_provider_update
        apply_provider_update(instance, provider_values)
        _set_integration_secrets(instance, secrets)
        fields = list(secrets)
        if provider_values:
            fields.extend(("email_provider", "email_provider_config"))
        if fields:
            instance.save(update_fields=fields)
        # A new space starts from the model default (`members`); `effective_default_audience` reads it as
        # `accounts` while membership is off, so creation is never refused for it.
        default = Makerspace._meta.get_field("event_default_registration_audience").default
        self._validate_event_default(instance, validated_data, previous=default)
        if (domain_verification.is_self_host() and instance.frontend_domain
                and domain_verification.is_operator(self.context["request"].user)):
            instance.frontend_domain_status = Makerspace.DomainStatus.VERIFIED
            instance.domain_verified_at = timezone.now()
            instance.save(
                update_fields=[
                    "frontend_domain_status",
                    "domain_verified_at",
                    "updated_at",
                ]
            )
        if install_profile_id is not None:
            from apps.makerspaces.space_pack_services import apply_saved_profile
            apply_saved_profile(self.context["request"].user, instance, install_profile_id)
            instance.refresh_from_db()
        if setup is not None:
            from apps.makerspaces.creation_setup import configure_creation
            configure_creation(self.context["request"].user, instance, setup)
        if setup is None or "modules" not in setup:
            # Decision 295: an organization workspace starts with Events, Memberships and
            # Bookings; an explicit module choice in the creation setup wins.
            from apps.makerspaces.space_kind import apply_kind_defaults
            apply_kind_defaults(self.context["request"].user, instance)
            instance.refresh_from_db()
        from apps.organizations.services_owner import assign_owner_organization
        assign_owner_organization(
            self.context["request"].user, instance.pk,
            organization_id=organization_id, new_name=organization_name,
        )
        return instance

    def update(self, instance, validated_data):
        require_secret_step_up(self.context.get("request"), validated_data)
        if "kind" in validated_data and validated_data["kind"] != instance.kind:
            raise serializers.ValidationError({"kind": gettext("The kind of a space is chosen when it is created.")})
        validated_data.pop("kind", None)
        owner_fields = {field: "Choose an owner organization only when creating a makerspace."
                        for field in ("organization_id", "organization_name") if field in validated_data}
        if owner_fields:
            raise serializers.ValidationError(owner_fields)
        if "creation_setup" in validated_data:
            raise serializers.ValidationError({"creation_setup": gettext("Use setup only when creating a makerspace.")})
        if "install_profile_id" in validated_data:
            raise serializers.ValidationError({"install_profile_id": gettext("Choose a profile only when creating a makerspace.")})
        missing = object()
        public_display_name = validated_data.pop("public_display_name", missing)

        with transaction.atomic():
            locked = lock_makerspace(instance.pk, role="write", no_key=True)
            # Against the locked row, while the typed secrets are still in the data (B13-r3 F1).
            require_password_for_smtp_host_change(validated_data, locked)
            secrets = _pop_integration_secrets(validated_data)
            if "enabled_features" in validated_data:
                from apps.makerspaces.settings_authority import require_money_switches
                from apps.makerspaces.switch_off_guards import require_switch_off_allowed
                require_money_switches(self.context["request"].user, locked, locked.enabled_features,
                                       validated_data["enabled_features"])
                from apps.makerspaces.staff_limit_release import require_staff_limits_confirmed
                require_switch_off_allowed(locked.pk, validated_data["enabled_features"])
                require_staff_limits_confirmed(locked, locked.enabled_modules, validated_data["enabled_features"],
                                               getattr(self, "staff_limits_confirmed", False))
            old_domain = locked.frontend_domain
            old_audience = locked.event_default_registration_audience
            actor = self.context["request"].user
            is_superadmin = actor.is_superuser or actor.role == User.Role.SUPERADMIN
            from apps.integrations.email_provider_serializers import apply_provider_update
            apply_provider_update(locked, validated_data)
            hidden_before = locked.hidden_from_central_directory
            hidden_decision = self._hidden_decision(actor, locked, validated_data)
            if "resource_limit_overrides" in validated_data:
                from apps.makerspaces.limits_storage_backfill import backfill_if_newly_limited
                backfill_if_newly_limited(locked, locked.resource_limit_overrides, validated_data["resource_limit_overrides"])
            for field, value in validated_data.items():
                setattr(locked, field, value)
            self._validate_event_default(locked, validated_data, previous=old_audience)
            if (
                "frontend_domain" in validated_data
                and validated_data["frontend_domain"] != old_domain
            ):
                self._apply_frontend_domain_change(
                    locked, validated_data["frontend_domain"], is_superadmin
                )
            if public_display_name is not missing:
                branding = dict(locked.branding_config or {})
                branding["display_name"] = public_display_name
                locked.branding_config = branding
            _set_integration_secrets(locked, secrets)
            locked.save()
            if hidden_decision is not None:
                from apps.makerspaces.settings_authority import record_change
                record_change(actor, locked, HIDDEN_MODULE, HIDDEN_KEY, hidden_before,
                              locked.hidden_from_central_directory, hidden_decision)
            from apps.makerspaces.membership_admission_settings import sync_legacy_settings
            sync_legacy_settings(actor, locked, validated_data)
            return locked

    @staticmethod
    def _hidden_decision(actor, locked, validated_data):
        """#192: "hide from the platform" is the Space Manager's own setting, written
        through the settings authority and audited as `settings.changed`."""
        current = locked.hidden_from_central_directory
        if validated_data.get("hidden_from_central_directory", current) == current:
            return None
        from apps.makerspaces.settings_authority import assert_setting_write
        return assert_setting_write(actor, locked, HIDDEN_MODULE, HIDDEN_KEY)

    @staticmethod
    def _apply_frontend_domain_change(locked, frontend_domain, is_superadmin):
        # #192: a Space Manager may set the domain on self-host too; only the superadmin's
        # is trusted at once, a Space Manager's waits for the DNS TXT proof (VERIFIED gate).
        domain_verification.apply_domain_change(locked, frontend_domain, operator_trusted=is_superadmin)
