from django import forms
from django.core import signing
from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError as ApiValidationError
from apps.core.lock_order import lock_makerspace_rows
from apps.core.input_bounds import FERNET_200_MAX_BYTES, MaxUtf8BytesValidator
from unfold.widgets import (
    UnfoldAdminEmailInputWidget,
    UnfoldAdminIntegerFieldWidget,
    UnfoldAdminPasswordWidget,
    UnfoldAdminTextInputWidget,
    UnfoldBooleanSwitchWidget,
)

from apps.apiclients.models import ApiClient
from apps.integrations.smtp_validation import require_password_for_smtp_host_change, validate_smtp_settings
from apps.tenant_migration.gate_runtime import assert_write_allowed

SETTINGS_FIELDS = (
    "telegram_group_chat_id", "smtp_host", "smtp_port", "smtp_username",
    "smtp_use_tls", "smtp_use_ssl", "smtp_from_email",
)
SECRET_FIELDS = ("telegram_bot_token", "smtp_password")
CLIENT_FIELDS = ("label", "makerspace", "allowed_origins", "is_active")
BASELINE_SALT = "apiclients.control.edit"


class ApiClientAdminForm(forms.ModelForm):
    edit_baseline = forms.CharField(required=False, widget=forms.HiddenInput)
    telegram_group_chat_id = forms.CharField(
        required=False, widget=UnfoldAdminTextInputWidget
    )
    telegram_bot_token = forms.CharField(
        required=False, widget=UnfoldAdminPasswordWidget(render_value=False),
        max_length=FERNET_200_MAX_BYTES, validators=[MaxUtf8BytesValidator(FERNET_200_MAX_BYTES)],
    )
    smtp_host = forms.CharField(required=False, widget=UnfoldAdminTextInputWidget)
    smtp_port = forms.IntegerField(
        required=False, min_value=1, widget=UnfoldAdminIntegerFieldWidget
    )
    smtp_username = forms.CharField(required=False, widget=UnfoldAdminTextInputWidget)
    smtp_password = forms.CharField(
        required=False, widget=UnfoldAdminPasswordWidget(render_value=False),
        max_length=FERNET_200_MAX_BYTES, validators=[MaxUtf8BytesValidator(FERNET_200_MAX_BYTES)],
    )
    smtp_use_tls = forms.BooleanField(required=False, widget=UnfoldBooleanSwitchWidget)
    smtp_use_ssl = forms.BooleanField(required=False, widget=UnfoldBooleanSwitchWidget)
    smtp_from_email = forms.EmailField(required=False, widget=UnfoldAdminEmailInputWidget)

    class Meta:
        model = ApiClient
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.editing = not self.instance._state.adding
        makerspace = getattr(self.instance, "makerspace", None)
        if makerspace:
            self.initial.update({field: getattr(makerspace, field) for field in SETTINGS_FIELDS})
            self.fields["telegram_bot_token"].help_text = (
                "Token is already set. Leave blank to keep it."
                if makerspace.telegram_bot_token
                else "Enter bot token."
            )
            self.fields["smtp_password"].help_text = (
                "SMTP password is already set. Leave blank to keep it."
                if makerspace.smtp_password
                else "Enter SMTP password."
            )
        if not self.editing:
            return
        baseline_key = self.add_prefix("edit_baseline")
        space_key = self.add_prefix("makerspace")
        if self.is_bound and space_key not in self.data:
            self.data = self.data.copy()
            self.data[space_key] = self.instance.makerspace_id or ""
        baseline = self.data.get(baseline_key) if self.is_bound else None
        self.baseline_invalid = False
        if baseline:
            try:
                original = signing.loads(baseline, salt=BASELINE_SALT)
                if original["client"] != self.instance.pk or original["values"]["makerspace"] != self.instance.makerspace_id:
                    raise signing.BadSignature()
                self.initial.update(original["values"])
                self.initial["edit_baseline"] = baseline
            except signing.BadSignature:
                self.baseline_invalid = True
        elif not self.is_bound:
            values = {field: self.initial.get(field) for field in (*CLIENT_FIELDS, *SETTINGS_FIELDS)}
            self.initial["edit_baseline"] = signing.dumps(
                {"client": self.instance.pk, "values": values}, salt=BASELINE_SALT,
            )
        self.has_edit_baseline = bool(baseline)

    @transaction.atomic
    def clean(self):
        cleaned = super().clean()
        if getattr(self, "baseline_invalid", False):
            raise forms.ValidationError(gettext("This API client edit is stale. Reload the form and try again."))
        original_id = self.instance.makerspace_id
        space_id = getattr(cleaned.get("makerspace"), "pk", None)
        for pk in sorted({original_id, space_id} - {None}):
            assert_write_allowed(pk)
        spaces = {space.pk: space for space in lock_makerspace_rows({original_id, space_id} - {None}, role="write", no_key=True).order_by("pk")}
        if self.editing:
            current = ApiClient.objects.select_for_update().filter(pk=self.instance.pk).first()
            if current is None or current.makerspace_id != original_id:
                raise forms.ValidationError(gettext("This API client edit is stale. Reload the form and try again."))
            if "is_active" not in self.changed_data:
                cleaned["is_active"] = current.is_active
        if self.editing and original_id != space_id:
            return cleaned
        changes = self.integration_changes(cleaned)
        smtp_changes = {field: changes[field] for field in (
            "smtp_host", "smtp_port", "smtp_username", "smtp_use_tls", "smtp_use_ssl",
        ) if field in changes}
        if smtp_changes:
            validate_smtp_settings(smtp_changes, spaces.get(space_id))
            self._require_smtp_password(changes, spaces.get(space_id))
        return cleaned

    def _require_smtp_password(self, changes, space):
        """The API's rule: a saved password is typed again before it goes to a new server or in clear text."""
        if space is None:
            return
        typed = {key: value for key, value in changes.items() if key != "smtp_password" or value}
        try:
            require_password_for_smtp_host_change(typed, space)
        except ApiValidationError as exc:
            self.add_error("smtp_password", [str(message) for message in exc.detail["smtp_password"]])

    def integration_changes(self, cleaned):
        if self.editing and not self.has_edit_baseline:
            return {}
        # Unchecked checkboxes are normally omitted by the browser. Treat that as
        # an edit only when the full SMTP editor is present on an existing client.
        full_smtp_form = self.editing and self.add_prefix("smtp_host") in self.data
        return {
            field: cleaned[field] for field in self.changed_data
            if field in (*SETTINGS_FIELDS, *SECRET_FIELDS) and field in cleaned and (
                self.add_prefix(field) in self.data
                or (full_smtp_form and field in {"smtp_use_tls", "smtp_use_ssl"})
            )
        }
