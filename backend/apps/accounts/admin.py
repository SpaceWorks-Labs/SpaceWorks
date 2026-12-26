from django import forms
from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.admin.utils import unquote
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.translation import gettext
from unfold.admin import ModelAdmin
from unfold.forms import AdminPasswordChangeForm
from . import control_password
from .admin_account_forms import AccountUserChangeForm, PlatformUserCreationForm
from .admin_membership_inlines import MakerspaceMembershipInline, StaffTrackMembershipInline, SecurityAlertInline
from .admin_staff_lifecycle import StaffLifecycleAdminMixin
from .admin_mfa_reset import MfaResetAdminMixin
from .admin_pii_access import PersonPiiRevealAdminMixin, PlatformPiiAccessGrantAdmin  # noqa: F401 (registers)
from .admin_pii_masking import PiiMaskingAdminMixin
from rest_framework.exceptions import APIException

from apps.accounts.models import User
from apps.accounts.staff_identity import is_person, is_shell, person_q
from apps.accounts.staff_account_lifecycle import lock_standing, record_in_spaces, restore_standing
from apps.accounts.principal_guards import (
    refuse_anonymous_requester_access_mutation,
    refuse_anonymous_requester_credential,
)
from apps.accounts.transition_services import (
    WalkInTransitionError,
    transition_walk_in_to_account,
)
from apps.admin_api.services_user_access import reset_user_password
from apps.audit import services as audit
from apps.makerspaces.whole_space_managers import refuse_suspension
from config.admin_access import SuperuserOnlyModelAdmin
from django.utils.translation import gettext_lazy


class RestrictAccessForm(forms.Form):
    status = forms.ChoiceField(
        choices=[
            choice
            for choice in User.AccessStatus.choices
            if choice[0] != User.AccessStatus.ACTIVE
        ],
        required=True,
    )
    reason = forms.CharField(required=True, widget=forms.Textarea)


@admin.register(User)
class UserAdmin(PersonPiiRevealAdminMixin, PiiMaskingAdminMixin, StaffLifecycleAdminMixin, MfaResetAdminMixin,
                SuperuserOnlyModelAdmin, DjangoUserAdmin, ModelAdmin):
    actions = ["restrict_access", "restore_access", "reset_password_selected", "reset_two_step",
               "disable_account", "enable_account"]
    pii_person_path, pii_extra_fields = "", ("restriction_reason",)
    form = AccountUserChangeForm
    add_form = PlatformUserCreationForm
    change_password_form = AdminPasswordChangeForm
    fieldsets = (
        (None, {"fields": ("username", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name", "email")}),
        ("Status", {"fields": ("account_kind", "staff_makerspace", "is_active", "is_staff", "is_superuser")}),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
        (
            "Space Works Access",
            {
                "fields": ("phone", "role", "access_status", "restriction_reason"),
            },
        ),
    )
    list_display = ("username", "email", "role", "access_status", "is_staff")
    list_filter = (
        "is_staff",
        "is_superuser",
        "is_active",
        "role",
        "access_status",
        "makerspace_memberships__makerspace",
    )
    filter_horizontal = ()
    inlines = (MakerspaceMembershipInline, StaffTrackMembershipInline, SecurityAlertInline)

    def get_search_results(self, request, queryset, search_term):
        # Django autocomplete calls the RELATED User admin, not the source form.
        # Organization community grants go to people, never platform accounts or shells.
        if (request.GET.get("app_label"), request.GET.get("model_name"), request.GET.get("field_name")) == (
            "organizations", "organizationmembership", "user",
        ):
            queryset = queryset.filter(person_q())
        return super().get_search_results(request, queryset, search_term)

    def user_change_password(self, request, id, form_url=""):
        """A password set here ends the account's sessions, is audited and sends the ``password_changed`` alert."""
        if request.method != "POST":
            return self._user_change_password(request, id, form_url)
        try:
            pk = self.model._meta.pk.to_python(unquote(id))
        except ValidationError:
            return self._user_change_password(request, id, form_url)
        from apps.accounts.authority_notice_signals import lock_access_user

        with transaction.atomic():
            locked = lock_access_user(pk, no_key=False)
            before = locked.password if locked is not None else None
            response = self._user_change_password(request, id, form_url)
            target = User.objects.filter(pk=pk).first()
            if target is not None and target.password != before:
                control_password.password_was_set(request, target)
            return response

    def _user_change_password(self, request, id, form_url=""):
        """Make the inherited password form an explicit account transition."""
        user = self.get_object(request, unquote(id))
        if user is not None and is_shell(user):
            raise PermissionDenied(gettext("A retired or merged account never signs in again."))
        if request.method == "POST" and user is not None:
            try:
                refuse_anonymous_requester_credential(user)
            except APIException as exc:
                self.message_user(request, _api_exception_message(exc), level=messages.ERROR)
                return HttpResponseRedirect(
                    reverse(
                        f"{self.admin_site.name}:{user._meta.app_label}_{user._meta.model_name}_change",
                        args=(user.pk,),
                    )
                )
        if (
            request.method != "POST"
            or user is None
            or not user.is_walk_in
            or not self.has_change_permission(request, user)
        ):
            return super().user_change_password(request, id, form_url)

        form = self.change_password_form(user, request.POST)
        if not form.is_valid() or not form.cleaned_data["set_usable_password"]:
            return super().user_change_password(request, id, form_url)

        password, had_address = form.cleaned_data["password1"], bool(user.email)

        def write_password(locked_user):
            locked_user.set_password(password)
            locked_user.save(update_fields=["password"])

        try:
            user = transition_walk_in_to_account(
                user,
                actor=request.user,
                credential_writer=write_password,
            )
        except WalkInTransitionError:
            # A concurrent transition won the row lock. The record is now an ordinary
            # account, so the inherited form is again the correct writer.
            return super().user_change_password(request, id, form_url)

        form.user = user
        self.log_change(request, user, self.construct_change_message(request, form, None))
        messages.success(request, gettext("Password changed successfully."))
        if had_address:
            messages.warning(request, gettext("The e-mail address was removed, because nobody confirmed it. The person can add it after signing in."))
        update_session_auth_hash(request, user)
        return HttpResponseRedirect(
            reverse(
                f"{self.admin_site.name}:{user._meta.app_label}_{user._meta.model_name}_change",
                args=(user.pk,),
            )
        )

    @admin.action(description=gettext_lazy("Reset selected user passwords"))
    def reset_password_selected(self, request, queryset):
        self._refuse_lifecycle_bulk(queryset)
        succeeded, skipped = 0, 0
        for user in queryset:
            try:
                result = reset_user_password(request.user, user.pk)
            except APIException as exc:
                skipped += 1
                self.message_user(
                    request,
                    f"{user.username}: {_api_exception_message(exc)}",
                    level=messages.WARNING,
                )
            else:
                succeeded += 1
                self.message_user(
                    request,
                    f"{result.user.username}: {result.temporary_password}",
                    level=messages.SUCCESS,
                )
        self.message_user(
            request,
            f"Reset {succeeded} password(s); skipped {skipped}.",
            level=messages.SUCCESS if succeeded else messages.WARNING,
        )

    @admin.action(description=gettext_lazy("Restrict selected users"))
    def restrict_access(self, request, queryset):
        self._refuse_lifecycle_bulk(queryset)
        if "apply" not in request.POST:
            context = {
                **self.admin_site.each_context(request),
                "title": "Restrict selected users",
                "queryset": queryset,
                "opts": self.model._meta,
                "action_name": "restrict_access",
                "action_checkbox_name": ACTION_CHECKBOX_NAME,
                "status_choices": RestrictAccessForm.base_fields["status"].choices,
            }
            return TemplateResponse(
                request,
                "admin/accounts/restrict_access_action.html",
                context,
            )

        form = RestrictAccessForm(request.POST)
        if not form.is_valid():
            self.message_user(request, form.errors, level=messages.ERROR)
            return None

        success_count = 0
        status = form.cleaned_data["status"]
        reason = form.cleaned_data["reason"]
        from apps.card_designs.staff_card_hooks import after_user_access_changed
        for user in queryset:
            try:
                with lock_standing(user.pk) as (locked, community_spaces, staff_spaces):
                    if not is_person(locked):
                        raise PermissionDenied()
                    refuse_anonymous_requester_access_mutation(locked)
                    refuse_suspension(locked, staff_spaces)
                    previous = {"from": locked.access_status, "previous_reason": locked.restriction_reason}
                    locked.access_status, locked.restriction_reason = status, reason
                    locked.save(update_fields=["access_status", "restriction_reason"])
                    audit.record(request.user, "user.access_restricted", target=locked,
                                 meta={**previous, "to": status, "status": status, "reason": reason})
                    record_in_spaces(request.user, locked, previous["from"], *community_spaces, *staff_spaces)
                    after_user_access_changed(request.user, locked)
                    success_count += 1
            except APIException as exc:
                self.message_user(
                    request,
                    f"{user.username}: {_api_exception_message(exc)}",
                    level=messages.ERROR,
                )

        self.message_user(
            request,
            f"Restricted {success_count} user(s).",
            level=messages.SUCCESS,
        )
        return None

    @admin.action(description=gettext_lazy("Restore selected users"))
    def restore_access(self, request, queryset):
        self._refuse_lifecycle_bulk(queryset)
        success_count = 0
        for user in queryset:
            try:
                with lock_standing(user.pk) as (locked, community_spaces, staff_spaces):
                    if not is_person(locked):
                        raise PermissionDenied()
                    restore_standing(request.user, locked, community_spaces, staff_spaces)
            except APIException as exc:
                self.message_user(
                    request,
                    f"{user.username}: {_api_exception_message(exc)}",
                    level=messages.ERROR,
                )
            else:
                success_count += 1

        if success_count:
            self.message_user(
                request,
                f"Restored access for {success_count} user(s).",
                level=messages.SUCCESS,
            )


admin.site.unregister(Group)
admin.site.password_change = control_password.password_change  # revokes, audits and alerts (aud-security P2-F10)

from apps.accounts import admin_claim, admin_social, admin_tokens, admin_axes  # noqa: E402,F401
from apps.accounts import admin_password_reset, admin_attestation, admin_invitations  # noqa: E402,F401
from apps.accounts import admin_ip_access  # noqa: E402,F401 -- IP rules and automatic blocks (S-C)
from apps.accounts.admin_native_apps import NativeAppRegistrationAdmin  # noqa: E402,F401


def _api_exception_message(exc):
    detail = getattr(exc, "detail", None)
    if isinstance(detail, list):
        return "; ".join(str(item) for item in detail)
    if isinstance(detail, dict):
        return "; ".join(f"{key}: {value}" for key, value in detail.items())
    return str(detail or exc)
