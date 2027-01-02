"""The /control/ "Security" section of a makerspace: settings, platform locks, PII window.

Every write goes through ``security_settings`` / ``pii_access`` -- the same services as
the staff API -- behind the /control/ recent re-authentication step-up. The generic
capability matrix shows ``security.*`` keys read-only; they change only here.
"""

import re

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join
from rest_framework.exceptions import APIException

from apps.accounts import pii_access
from apps.accounts.pii_presentation import pii_visible
from apps.accounts.reauthentication import require_recent_reauth

from . import security_settings
from .security_settings_registry import REGISTRY
from django.utils.translation import gettext_lazy
from django.utils.translation import gettext

ACTIONS = ("set", "lock", "unlock", "open_pii", "close_pii")


class SecurityActionForm(forms.Form):
    action = forms.ChoiceField(choices=[(name, name) for name in ACTIONS])
    key = forms.ChoiceField(choices=[(setting.key, setting.label) for setting in REGISTRY], required=False)
    enabled = forms.BooleanField(required=False)
    # Number, choice or comma-separated list for a setting that is not on/off.
    value = forms.CharField(max_length=4000, required=False)
    note = forms.CharField(max_length=200, required=False)
    reason = forms.CharField(max_length=300, required=False, widget=forms.Textarea(attrs={"rows": 2}))


def _parsed(key, raw, *, floor):
    """The submitted value for ``key``: the on/off switch, or the typed number, choice or list.
    A lock on an on/off setting always forces its stricter value (#111 Q9)."""
    from .security_settings_registry import BOOL, INT, LIST, get

    setting = get(key)
    if setting.kind == BOOL:
        return setting.stricter(True, False) if floor else raw["enabled"]
    text = (raw["value"] or "").strip()
    if setting.kind == INT:
        try:
            return int(text)
        except ValueError as exc:
            raise ValidationError(gettext("%(label)s takes a whole number.") % {"label": setting.label}) from exc
    if setting.kind == LIST:
        return [item for item in re.split(r"[\s,]+", text) if item]
    return text


def _describe(row):
    value = "On" if row["value"] is True else "Off" if row["value"] is False else row["value"]
    if isinstance(value, list):
        value = ", ".join(value) or "(empty)"
    if row["lock"] is None:
        return f"{row['label']}: {value}"
    note = f" ({row['lock']['note']})" if row["lock"]["note"] else ""
    return f"{row['label']}: {value} - locked by platform at {row['lock']['floor']}{note}"


def _error_message(exc):
    detail = getattr(exc, "detail", None)
    if isinstance(detail, dict):
        detail = detail.get("detail") or {key: value for key, value in detail.items() if key != "code"}
    errors = exc.messages if isinstance(exc, ValidationError) else ValidationError(detail or str(exc)).messages
    return " ".join(errors)


class MakerspaceSecurityAdminMixin:
    def get_urls(self):
        return [path("<int:object_id>/security/", self.admin_site.admin_view(self.security_view),
                     name="makerspaces_makerspace_security"), *super().get_urls()]

    def get_fieldsets(self, request, obj=None):
        fieldsets = list(super().get_fieldsets(request, obj))
        if obj is not None and obj.pk:
            fieldsets.append(("Security", {"fields": ("security_settings_summary",)}))
        return fieldsets

    def get_readonly_fields(self, request, obj=None):
        return (*super().get_readonly_fields(request, obj), "security_settings_summary")

    @admin.display(description=gettext_lazy("Security settings"))
    def security_settings_summary(self, obj):
        if not obj or not obj.pk:
            return "Save this makerspace first."
        rows = format_html_join("", "<li>{}</li>", ((_describe(row),) for row in security_settings.effective(obj)))
        url = reverse("admin:makerspaces_makerspace_security", args=[obj.pk])
        return format_html('<ul>{}</ul><a href="{}">Manage security and personal data access</a>', rows, url)

    def security_view(self, request, object_id):
        space = self.get_object(request, str(object_id))
        if space is None or not self.has_view_permission(request, space):
            raise PermissionDenied()
        if request.method == "POST":
            from apps.accounts.reauthentication_control import RecentReauthenticationAdminMixin
            response = RecentReauthenticationAdminMixin()._recent_redirect(request)
            if response is not None:
                return response
            require_recent_reauth(request)
            form = SecurityActionForm(request.POST)
            # A setting is a write the repair may make; opening a personal data window is not widened.
            if form.is_valid() and form.cleaned_data["action"] in {"set", "lock", "unlock"}:
                return self.repair_write(request, lambda: self._submit_security(request, space, form))
            return self._submit_security(request, space, form)
        pii_access.sweep_expired(makerspace_id=space.pk)
        return TemplateResponse(request, "admin/makerspaces/security_settings.html", {
            **self.admin_site.each_context(request), "title": f"Security at {space.name}", "space": space,
            "settings": security_settings.effective(space), "pii_visible": pii_visible(request.user, space.pk),
            "own_window": pii_access.active_grants(request.user).filter(makerspace=space).first(),
            "opts": self.model._meta,
        })

    def _submit_security(self, request, space, form):
        if form.is_valid():
            try:
                self._apply_security_action(request, space, form.cleaned_data)
            except (ValidationError, APIException) as exc:
                if hasattr(exc, "admission_tenant_id"):
                    raise  # a space closed for changes: the repair path says so in its own sentence
                self.message_user(request, _error_message(exc), messages.ERROR)
            else:
                self.message_user(request, "Saved.", messages.SUCCESS)
        else:
            self.message_user(request, "Check the form and try again.", messages.ERROR)
        return redirect(reverse("admin:makerspaces_makerspace_security", args=[space.pk]))

    def _apply_security_action(self, request, space, data):
        action, key, actor = data["action"], data["key"], request.user
        if action in {"set", "lock", "unlock"} and not key:
            raise ValidationError(gettext("Choose a setting."))
        if action == "set":
            security_settings.set_setting(actor, space, key, _parsed(key, data, floor=False),
                                          via=security_settings.PLATFORM)
        elif action == "lock":
            security_settings.lock(actor, space, key, _parsed(key, data, floor=True), data["note"])
        elif action == "unlock":
            security_settings.unlock(actor, space, key)
        elif action == "open_pii":
            pii_access.open_grant(actor, space, data["reason"])
        else:
            grant = pii_access.active_grants(actor).filter(makerspace=space).first()
            if grant is None:
                raise ValidationError(gettext("Personal data access is not open here."))
            pii_access.close_grant(actor, grant)
