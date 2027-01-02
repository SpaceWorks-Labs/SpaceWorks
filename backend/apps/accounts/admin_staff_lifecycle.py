"""/control/ guards and the superadmin's Disable / Re-enable account actions (Q8).

Turning an account off goes through ``staff_account_lifecycle.disable_account`` (every
session and device grant revoked, every staff row revoked, audited ``account.disabled``),
behind the control step-up, so ``is_active`` is never edited directly on the form.
Space Managers no longer set staff passwords (#66): those actions are gone.
"""

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.template.response import TemplateResponse
from rest_framework.exceptions import APIException

from apps.accounts import staff_account_lifecycle as lifecycle
from apps.accounts.reauthentication import require_recent_reauth
from apps.accounts.staff_identity import is_person, person_q
from django.utils.translation import gettext_lazy
from django.utils.translation import gettext


class DisableAccountForm(forms.Form):
    reason = forms.CharField(min_length=3, max_length=200, widget=forms.Textarea)


class StaffLifecycleAdminMixin:
    def get_readonly_fields(self, request, obj=None):
        fields = tuple(super().get_readonly_fields(request, obj)) + (
            "account_kind", "staff_makerspace", "access_status", "restriction_reason",
        )
        if obj is not None:
            fields += ("is_active",)
        if obj is not None and not is_person(obj):
            fields += ("is_staff", "is_superuser", "role")
        return fields

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        if change:
            from .authority_notice_signals import lock_access_user

            locked = lock_access_user(obj.pk, no_key=False)
            if locked is None:
                raise type(obj).DoesNotExist
            preserved = {"password", *self.get_readonly_fields(request, locked)}
            for field in obj._meta.concrete_fields:
                if field.name in preserved:
                    setattr(obj, field.attname, getattr(locked, field.attname))
        super().save_model(request, obj, form, change)
        if change and (locked.email or "").strip().lower() != (obj.email or "").strip().lower():
            from .email_change_undo import changed_in_control

            changed_in_control(request, obj, locked)

    def has_delete_permission(self, request, obj=None):
        return bool((obj is None or is_person(obj)) and super().has_delete_permission(request, obj))

    @transaction.atomic
    def delete_model(self, request, obj):
        from .booking_decision_deletion import admit_creator_cleanup, clear_booking_decision_creators

        if not is_person(obj):
            raise PermissionDenied(gettext("Platform accounts and inert shells cannot be deleted."))
        tenant_ids = admit_creator_cleanup([obj.pk])
        locked = type(obj)._base_manager.select_for_update().get(pk=obj.pk)
        if not is_person(locked):
            raise PermissionDenied(gettext("Platform accounts and inert shells cannot be deleted."))
        clear_booking_decision_creators([locked.pk], tenant_ids)
        return super().delete_model(request, locked)

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        from .booking_decision_deletion import admit_creator_cleanup, clear_booking_decision_creators

        if queryset.exclude(person_q()).exists():
            raise PermissionDenied(gettext("Platform accounts and inert shells cannot be deleted."))
        ids = list(queryset.order_by("pk").values_list("pk", flat=True))
        tenant_ids = admit_creator_cleanup(ids)
        locked = list(queryset.model._base_manager.select_for_update().filter(pk__in=ids).order_by("pk"))
        if len(locked) != len(ids) or any(not is_person(user) for user in locked):
            raise PermissionDenied(gettext("Platform accounts and inert shells cannot be deleted."))
        clear_booking_decision_creators(ids, tenant_ids)
        return super().delete_queryset(request, queryset.filter(pk__in=ids))

    def _refuse_lifecycle_bulk(self, queryset):
        """The bulk reset/restrict/restore actions act on personal accounts only; a platform
        account or inert shell in the selection refuses the whole batch (403)."""
        if queryset.exclude(person_q()).exists():
            raise PermissionDenied(gettext("Platform accounts and inert shells require their explicit lifecycle actions."))

    def _one_person(self, request, queryset):
        try:
            require_recent_reauth(request)
        except APIException as exc:
            self.message_user(request, str(getattr(exc, "detail", exc)), level=messages.ERROR)
            return None
        if queryset.count() != 1 or not is_person(queryset.first()):
            self.message_user(request, "Choose exactly one personal account.", level=messages.ERROR)
            return None
        return queryset.get()

    def _run(self, request, operation, success):
        try:
            operation()
        except APIException as exc:
            self.message_user(request, str(getattr(exc, "detail", exc)), level=messages.ERROR)
            return None
        self.message_user(request, success, level=messages.SUCCESS)
        return None

    @admin.action(description=gettext_lazy("Disable account (one person)"))
    def disable_account(self, request, queryset):
        person = self._one_person(request, queryset)
        if person is None:
            return None
        if "apply" not in request.POST:
            return TemplateResponse(request, "admin/accounts/disable_account_action.html", {
                **self.admin_site.each_context(request), "title": gettext("Disable account"), "person": person,
                "opts": self.model._meta, "action_name": "disable_account",
                "action_checkbox_name": ACTION_CHECKBOX_NAME, "form": DisableAccountForm(),
            })
        form = DisableAccountForm(request.POST)
        if not form.is_valid():
            self.message_user(request, "Give a reason (3 to 200 characters).", level=messages.ERROR)
            return None
        return self._run(request, lambda: lifecycle.disable_account(
            request.user, person.pk, reason=form.cleaned_data["reason"]),
            "Account disabled. Every session has ended and its staff roles are revoked.")

    @admin.action(description=gettext_lazy("Re-enable account (one person)"))
    def enable_account(self, request, queryset):
        person = self._one_person(request, queryset)
        if person is None:
            return None
        return self._run(request, lambda: lifecycle.enable_account(request.user, person.pk),
                         "Account re-enabled. Restore its staff roles per makerspace if needed.")


class ReadOnlyMembershipInlineMixin:
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False
