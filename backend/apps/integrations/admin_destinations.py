from django.utils.translation import gettext_lazy
from django import forms
from django.contrib import admin
from unfold.admin import ModelAdmin, TabularInline

from apps.integrations.models_destinations import (
    DestinationCategoryScope,
    DestinationMachineScope,
    DestinationMachineTypeScope,
    NotificationDestination,
    WEBHOOK_CHANNELS,
)
from apps.integrations.notification_enums import ChatNotificationChannel
from apps.integrations.outbound_names import destination_carries_names, require_window
from apps.integrations.outbound_names_admin import NamesWindowAdminMixin
from apps.integrations.webhook_validation import (
    UnsafeWebhookUrl,
    resolve_webhook_target,
)
from apps.integrations.webhook_secrets import generate_signing_secret
from apps.makerspaces.admin_limits import CapacityAdminMixin
from config.admin_access import SuperuserOnlyModelAdmin
from django.utils.translation import gettext


class NotificationDestinationAdminForm(forms.ModelForm):
    # Write-only: the stored value is Fernet ciphertext, and echoing a decrypted webhook
    # into a form field would put a live credential in an HTML response and in the
    # browser's autofill. Leaving it blank keeps the existing credential.
    new_webhook_url = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text="Leave blank to keep the current webhook URL.",
    )

    class Meta:
        model = NotificationDestination
        exclude = ("webhook_url", "signing_secret", "previous_signing_secret", "previous_secret_valid_until")

    def clean(self):
        cleaned = super().clean()
        channel = cleaned.get("channel")
        chat_id = (cleaned.get("telegram_chat_id") or "").strip()
        raw_webhook = (cleaned.get("new_webhook_url") or "").strip()
        has_webhook = bool(raw_webhook or self.instance.webhook_url)

        if channel == ChatNotificationChannel.TELEGRAM:
            if not chat_id:
                raise forms.ValidationError(
                    {"telegram_chat_id": gettext("A Telegram destination needs a chat id.")}
                )
            if raw_webhook:
                raise forms.ValidationError(
                    {"new_webhook_url": gettext("Telegram destinations use a chat id, not a webhook.")}
                )
        elif channel in WEBHOOK_CHANNELS:
            if not has_webhook:
                raise forms.ValidationError(
                    {"new_webhook_url": gettext("This channel needs an incoming-webhook URL.")}
                )
            if chat_id:
                raise forms.ValidationError(
                    {"telegram_chat_id": gettext("Only Telegram destinations carry a chat id.")}
                )
            if raw_webhook:
                try:
                    resolve_webhook_target(raw_webhook)
                except UnsafeWebhookUrl as exc:
                    raise forms.ValidationError(
                        {"new_webhook_url": str(exc)}
                    ) from exc
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        raw_webhook = (self.cleaned_data.get("new_webhook_url") or "").strip()
        if raw_webhook:
            instance.set_webhook_url(raw_webhook)
        if instance.channel == ChatNotificationChannel.TELEGRAM:
            instance.webhook_url = ""
        else:
            instance.telegram_chat_id = ""
        # A signed webhook with no secret never delivers. The value is not shown here; a space
        # manager rotates it in the console to read one for the receiver.
        if instance.channel == ChatNotificationChannel.WEBHOOK and not instance.signing_secret:
            instance.set_signing_secret(generate_signing_secret())
        if commit:
            instance.save()
        return instance


class DestinationMachineTypeScopeInline(TabularInline):
    model = DestinationMachineTypeScope
    extra = 0


class DestinationMachineScopeInline(TabularInline):
    model = DestinationMachineScope
    extra = 0


class DestinationCategoryScopeInline(TabularInline):
    model = DestinationCategoryScope
    extra = 0


@admin.register(NotificationDestination)
class NotificationDestinationAdmin(NamesWindowAdminMixin, CapacityAdminMixin, SuperuserOnlyModelAdmin, ModelAdmin):
    """A room a makerspace posts into. No scope links means space-wide."""

    quota_key = "webhook_endpoints"
    capacity_lock_role = "write"

    form = NotificationDestinationAdminForm
    inlines = [
        DestinationMachineTypeScopeInline,
        DestinationMachineScopeInline,
        DestinationCategoryScopeInline,
    ]
    list_display = ("makerspace", "channel", "label", "is_active", "credential_set", "updated_at")
    list_filter = ("makerspace", "channel", "is_active")
    search_fields = ("label",)
    readonly_fields = ("signing_secret_set", "created_at", "updated_at")

    def ask_names_window(self, user, form, cleaned):
        """Every save that leaves a room receiving names; switching it off stays open."""
        space = cleaned.get("makerspace")
        version = cleaned.get("payload_version", form.instance.payload_version)
        if space and cleaned.get("is_active") and destination_carries_names(cleaned.get("channel"), version):
            require_window(user, space.pk)

    @admin.display(boolean=True, description=gettext_lazy("Signing secret set"))
    def signing_secret_set(self, obj):
        return bool(obj and obj.signing_secret)

    @admin.display(boolean=True, description=gettext_lazy("Credential set"))
    def credential_set(self, obj):
        return bool(obj.webhook_url or obj.telegram_chat_id)
