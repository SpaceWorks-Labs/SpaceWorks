"""The /control/ side of ``outbound_names``: an admin form that points names somewhere asks for the window too.

backend-B09-r7 F2. The check runs in the form's ``clean``, so a refusal is a normal form error: the superadmin
opens a window and saves again.
"""

from django import forms
from rest_framework.exceptions import PermissionDenied


class NamesWindowAdminMixin:
    """Put before the ModelAdmin base and define ``ask_names_window(user, form, cleaned)``."""

    def get_form(self, request, obj=None, **kwargs):
        base = super().get_form(request, obj, **kwargs)
        model_admin = self

        class Guarded(base):
            def clean(self):
                cleaned = super().clean()
                try:
                    model_admin.ask_names_window(request.user, self, cleaned)
                except PermissionDenied as exc:
                    detail = exc.detail.get("detail", exc.detail) if isinstance(exc.detail, dict) else exc.detail
                    raise forms.ValidationError(str(detail)) from None
                return cleaned

        return Guarded
