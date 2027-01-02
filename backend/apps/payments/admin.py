from django.utils.translation import gettext_lazy
from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from unfold.admin import ModelAdmin

from apps.audit import services as audit
from apps.payments import closed_sessions
from apps.payments.credential_validation import (
    RAW_CREDENTIAL_FIELDS,
    raw_credential_is_unreadable,
    update_payment_settings,
    update_platform_payment_settings,
    validate_platform_credential_changes,
    validate_raw_credential_changes,
)
from apps.payments.currency_change import stored_prices
from apps.payments.models import (
    MakerspacePaymentSettings,
    PlatformStripeConnectSettings,
)
from apps.separability.tombstones import app_is_tombstoned
from config.admin_access import SuperuserOnlyModelAdmin


def _lock_settings_row(model, object_id):
    try:
        model.objects.select_for_update().get(pk=object_id)
    except (model.DoesNotExist, ValidationError, ValueError) as exc:
        raise Http404 from exc


def _release_closed_pages(model_admin, request, object_id, provider):
    """Stripe is asked here, before the row is locked for the form and the save."""
    changes = {field: request.POST[field] for field in RAW_CREDENTIAL_FIELDS if request.POST.get(field)}
    if not changes or not model_admin.has_change_permission(request):
        return
    stored = model_admin.get_object(request, object_id)
    if stored is not None:
        closed_sessions.release(provider, stored, changes, getattr(stored, "makerspace_id", None))


class MakerspacePaymentSettingsAdminForm(forms.ModelForm):
    stripe_publishable_key = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text="Leave blank to retain the existing publishable key.",
    )
    stripe_secret_key = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text="Leave blank to retain the existing secret key.",
    )
    stripe_webhook_secret = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text="Leave blank to retain the existing webhook secret.",
    )
    confirm_reprice = forms.BooleanField(
        required=False,
        label=gettext_lazy("Confirm the currency change"),
        help_text=gettext_lazy("Stored prices keep their amounts and are read in the new currency."),
    )

    class Meta:
        model = MakerspacePaymentSettings
        fields = (
            "makerspace",
            "stripe_publishable_key",
            "stripe_secret_key",
            "stripe_webhook_secret",
            "default_currency",
        )

    def save(self, commit=True):
        settings = super().save(commit=False)
        if commit:
            return update_payment_settings(settings, self.payment_setting_changes(),
                                           confirm_reprice=self.cleaned_data.get("confirm_reprice", False))
        return settings

    def payment_setting_changes(self):
        changes = {"default_currency": self.cleaned_data["default_currency"]}
        if self.instance._state.adding:
            changes["makerspace"] = self.cleaned_data["makerspace"]
        for field in (
            "stripe_publishable_key",
            "stripe_secret_key",
            "stripe_webhook_secret",
        ):
            if self.cleaned_data[field] or field in getattr(
                self, "_unreadable_raw_fields", ()
            ):
                changes[field] = self.cleaned_data[field]
        return changes

    def clean(self):
        cleaned_data = super().clean()
        self._unreadable_raw_fields = {
            field
            for field in RAW_CREDENTIAL_FIELDS
            if raw_credential_is_unreadable(self.instance, field)
        }
        credential_changes = {
            field: cleaned_data[field]
            for field in RAW_CREDENTIAL_FIELDS
            if cleaned_data.get(field)
            or field in self._unreadable_raw_fields
        }
        try:
            validate_raw_credential_changes(self.instance, credential_changes)
        except ValidationError as exc:
            for field, messages in exc.message_dict.items():
                self.add_error(field, messages)
        self._check_currency_change(cleaned_data)
        return cleaned_data

    def _check_currency_change(self, cleaned_data):
        makerspace = cleaned_data.get("makerspace") or (None if self.instance._state.adding
                                                        else self.instance.makerspace)
        after = (cleaned_data.get("default_currency") or "").strip().lower()
        before = self.initial.get("default_currency") or MakerspacePaymentSettings._meta.get_field(
            "default_currency").get_default()
        if (makerspace and after and before != after and not cleaned_data.get("confirm_reprice")
                and stored_prices(makerspace.pk)):
            self.add_error("confirm_reprice", gettext_lazy(
                "Prices are stored in the current currency. Confirm that the amounts stay the same."))


class MakerspacePaymentSettingsAdmin(SuperuserOnlyModelAdmin, ModelAdmin):
    form = MakerspacePaymentSettingsAdminForm
    list_display = ("makerspace", "configured", "default_currency")
    list_filter = ("makerspace",)
    search_fields = ("makerspace__name", "makerspace__slug", "makerspace__public_code")

    @admin.display(boolean=True, description=gettext_lazy("Configured"))
    def configured(self, obj):
        return obj.is_configured

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "makerspace") if obj is not None else fields

    def has_delete_permission(self, request, obj=None):
        return False

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method != "POST" or object_id is None:
            return super().changeform_view(request, object_id, form_url, extra_context)
        _release_closed_pages(self, request, object_id, "raw")
        with transaction.atomic():
            # Hold the same settings-first lock across form validation and save.
            _lock_settings_row(self.model, object_id)
            return super().changeform_view(
                request, object_id, form_url, extra_context
            )

    def save_model(self, request, obj, form, change):
        changes = form.payment_setting_changes()
        with transaction.atomic():
            updated = update_payment_settings(obj, changes, actor=request.user,
                                              confirm_reprice=form.cleaned_data.get("confirm_reprice", False))
            audit.record(
                request.user, "payments.settings_updated",
                makerspace=updated.makerspace, target=updated,
                meta={"via": "control", "changed_fields": sorted(set(form.changed_data) & set(changes)),
                      "provider": updated.provider},
            )
        for field in obj._meta.concrete_fields:
            setattr(obj, field.attname, getattr(updated, field.attname))


class PlatformStripeConnectSettingsAdminForm(forms.ModelForm):
    stripe_publishable_key = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text="Leave blank to retain the existing platform publishable key.",
    )
    stripe_secret_key = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text="Leave blank to retain the existing platform secret key.",
    )
    stripe_webhook_secret = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text="Leave blank to retain the existing platform webhook secret.",
    )

    class Meta:
        model = PlatformStripeConnectSettings
        fields = (
            "stripe_publishable_key",
            "stripe_secret_key",
            "stripe_webhook_secret",
            "stripe_connect_client_id",
            "application_fee_bps",
        )

    def save(self, commit=True):
        connect_settings = super().save(commit=False)
        if commit:
            return update_platform_payment_settings(
                connect_settings, self.payment_setting_changes()
            )
        return connect_settings

    def payment_setting_changes(self):
        changes = {
            "stripe_connect_client_id": self.cleaned_data[
                "stripe_connect_client_id"
            ],
            "application_fee_bps": self.cleaned_data["application_fee_bps"],
        }
        for field in (
            "stripe_publishable_key",
            "stripe_secret_key",
            "stripe_webhook_secret",
        ):
            if self.cleaned_data[field]:
                changes[field] = self.cleaned_data[field]
        return changes

    def clean(self):
        cleaned_data = super().clean()
        credential_changes = {
            field: cleaned_data[field]
            for field in RAW_CREDENTIAL_FIELDS
            if cleaned_data.get(field)
        }
        try:
            validate_platform_credential_changes(self.instance, credential_changes)
        except ValidationError as exc:
            for field, messages in exc.message_dict.items():
                self.add_error(field, messages)
        return cleaned_data


class PlatformStripeConnectSettingsAdmin(SuperuserOnlyModelAdmin, ModelAdmin):
    form = PlatformStripeConnectSettingsAdminForm
    list_display = (
        "stripe_connect_client_id",
        "application_fee_bps",
        "updated_at",
    )

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not self.model.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        if request.method != "POST" or object_id is None:
            return super().changeform_view(request, object_id, form_url, extra_context)
        _release_closed_pages(self, request, object_id, "connect")
        with transaction.atomic():
            # Hold the shared platform-first lock across form validation and save.
            _lock_settings_row(self.model, object_id)
            return super().changeform_view(
                request, object_id, form_url, extra_context
            )

    def save_model(self, request, obj, form, change):
        changes = form.payment_setting_changes()
        updated = update_platform_payment_settings(obj, changes)
        audit.record(
            request.user,
            "platform.stripe_connect_settings_updated",
            target=updated,
            meta={"changed_fields": sorted(set(form.changed_data) & set(changes)), "provider": "stripe_connect"},
        )
        for field in obj._meta.concrete_fields:
            setattr(obj, field.attname, getattr(updated, field.attname))


# Registered only while the deployment ships payments. `app_is_tombstoned` rather than
# `runtime_active` because django.contrib.admin autodiscovers every admin.py *before* the
# owning app's ready() has registered anything -- the manifest is not populated yet.
# The classes stay defined either way so the module still imports.
if not app_is_tombstoned("payments_rail"):
    admin.site.register(MakerspacePaymentSettings, MakerspacePaymentSettingsAdmin)
    admin.site.register(PlatformStripeConnectSettings, PlatformStripeConnectSettingsAdmin)

# The core ledger is listed read-only whatever happens to the rail (0.12.0, /control/ Money).
from apps.payments import admin_ledger  # noqa: E402,F401
